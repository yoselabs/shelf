"""Per-function shape metrics over Python source, one AST pass.

- cc        cyclomatic complexity, radon-style: boolean operators, comprehensions and asserts
            count, which ruff's mccabe (C901) does not.
- branches  if / loop / ternary / except / match-case nodes.
- stmts     statements in the body.
- fanout    distinct collaborators called: `self._x.*`, an imported or local name, a module.
            Builtins do not count.
- io        kinds of side effect, by callee name: fs, proc, net, db, clock, env. Blind to IO
            behind an injected collaborator or a library, so it is reported, never gated.

Nested defs and lambdas count toward the enclosing function or method. Rows are keyed by the
qualified name (`Class.method`, `Outer.Inner.method`), which survives a line shift.
"""

from __future__ import annotations

import ast
import builtins
from dataclasses import asdict, dataclass
from typing import Any

from content_digest import digest_text

_BUILTINS = set(dir(builtins))

_FS_ATTR = {
    "write_text", "write_bytes", "read_text", "read_bytes", "mkdir", "unlink", "rename", "replace", "rmdir",
    "touch", "iterdir", "glob", "rglob", "stat", "lstat", "exists", "is_file", "is_dir", "chmod", "symlink_to",
    "open", "resolve", "makedirs", "remove", "listdir", "scandir", "walk", "fsync", "rmtree", "copy", "copy2",
    "copyfile", "copytree", "move", "mkstemp", "mkdtemp", "NamedTemporaryFile", "TemporaryDirectory", "link",
    "truncate", "flock", "lockf", "samefile", "expanduser", "home", "cwd",
}  # fmt: skip
_PROC_MOD = {"subprocess", "signal"}
_PROC_ATTR = {
    "Popen", "create_subprocess_exec", "create_subprocess_shell", "kill", "killpg", "getpid", "getppid",
    "waitpid", "execv", "execvp", "fork", "spawn", "terminate", "communicate", "send_signal", "setrlimit", "setsid",
}  # fmt: skip
_NET_MOD = {"socket", "httpx", "requests", "urllib", "http", "uvicorn", "aiohttp", "websockets"}
_NET_ATTR = {"connect_ex", "bind", "listen", "accept", "getaddrinfo", "create_connection", "post", "get_json", "urlopen"}
_DB_MOD = {"sqlite3", "sqlite_vec"}
_DB_ATTR = {"execute", "executemany", "executescript", "commit", "rollback", "cursor", "fetchall", "fetchone", "fetchmany"}
_CLOCK = {
    ("time", "time"), ("time", "monotonic"), ("time", "sleep"), ("time", "perf_counter"), ("time", "time_ns"),
    ("time", "monotonic_ns"), ("datetime", "now"), ("datetime", "utcnow"), ("date", "today"), ("asyncio", "sleep"),
    ("uuid", "uuid4"), ("secrets", "token_urlsafe"), ("secrets", "token_hex"), ("random", "random"),
}  # fmt: skip
_NOT_FS_HEADS = {"json", "yaml", "re", "dict", "list", "str"}


@dataclass(frozen=True)
class Shape:
    qual: str
    line: int
    end: int
    cc: int
    branches: int
    stmts: int
    fanout: int
    io: tuple[str, ...]
    src_hash: str

    def asdict(self) -> dict[str, Any]:  # Any: JSON-shaped row
        return asdict(self)


def _dotted(node: ast.expr) -> list[str]:
    parts: list[str] = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if isinstance(node, ast.Name):
        parts.append(node.id)
    elif isinstance(node, ast.Call):
        parts.append("()")
    return list(reversed(parts))


def _io_kind(call: ast.Call) -> str | None:  # noqa: PLR0911 — one return per kind, read top to bottom
    d = _dotted(call.func)
    if not d:
        return None
    head, last, full = d[0], d[-1], ".".join(d)
    if head in _PROC_MOD or (last in _PROC_ATTR and head in {"os", "asyncio", "proc", "p", "process", "self"}):
        return "proc"
    if head in _DB_MOD or last in _DB_ATTR:
        return "db"
    if head in _NET_MOD or last in _NET_ATTR:
        return "net"
    if len(d) >= 2 and (d[-2], last) in _CLOCK:
        return "clock"
    if head == "os" and last in {"getenv", "putenv", "unsetenv"}:
        return "env"
    if head in {"shutil", "tempfile", "fcntl"}:
        return "fs"
    if full.startswith("os.path.") and last in {"exists", "isfile", "isdir", "getmtime", "getsize"}:
        return "fs"
    if full == "open" or (len(d) >= 2 and last in _FS_ATTR and head not in _NOT_FS_HEADS):
        return "fs"
    return None


def _cc_branches(fn: ast.AST) -> tuple[int, int]:
    cc, br = 1, 0
    for n in ast.walk(fn):
        if isinstance(n, (ast.If, ast.For, ast.AsyncFor, ast.While, ast.IfExp, ast.ExceptHandler, ast.match_case)):
            cc += 1
            br += 1
        elif isinstance(n, ast.BoolOp):
            cc += len(n.values) - 1
        elif isinstance(n, ast.comprehension):
            cc += 1 + len(n.ifs)
        elif isinstance(n, ast.Assert):
            cc += 1
    return cc, br


def _collaborators(fn: ast.AST) -> set[str]:
    out: set[str] = set()
    for c in ast.walk(fn):
        if not isinstance(c, ast.Call):
            continue
        f = c.func
        if isinstance(f, ast.Attribute):
            v = f.value
            if isinstance(v, ast.Attribute) and isinstance(v.value, ast.Name) and v.value.id == "self":
                out.add("self." + v.attr)
            elif isinstance(v, ast.Name) and v.id not in _BUILTINS and v.id != "self":
                out.add(v.id)
        elif isinstance(f, ast.Name) and f.id not in _BUILTINS:
            out.add(f.id)
    return out


def _io(fn: ast.AST) -> tuple[str, ...]:
    kinds = {k for c in ast.walk(fn) if isinstance(c, ast.Call) for k in [_io_kind(c)] if k}
    for n in ast.walk(fn):
        if isinstance(n, ast.Attribute) and _dotted(n) == ["os", "environ"]:
            kinds.add("env")
    return tuple(sorted(kinds))


def _shape(fn: ast.FunctionDef | ast.AsyncFunctionDef, qual: str) -> Shape:
    cc, br = _cc_branches(fn)
    body = ast.dump(ast.Module(body=fn.body, type_ignores=[]))
    return Shape(
        qual=qual,
        line=fn.lineno,
        end=fn.end_lineno or fn.lineno,
        cc=cc,
        branches=br,
        stmts=sum(1 for n in ast.walk(fn) if isinstance(n, ast.stmt)) - 1,
        fanout=len(_collaborators(fn)),
        io=_io(fn),
        src_hash=digest_text(body + ast.dump(fn.args), length=10),
    )


def functions(text: str | None) -> dict[str, Shape]:
    """Every module-level function and method (nested classes too) in `text`, by qualified name."""
    out: dict[str, Shape] = {}
    if text is None:
        return out

    def visit(body: list[ast.stmt], prefix: str) -> None:
        for n in body:
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
                out[prefix + n.name] = _shape(n, prefix + n.name)
            elif isinstance(n, ast.ClassDef):
                visit(n.body, f"{prefix}{n.name}.")

    visit(ast.parse(text).body, "")
    return out
