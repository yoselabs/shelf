"""Which function a unit test aims at: the act of its Arrange-Act-Assert, resolved through the test file's imports.

The act target is the last call into the code under test in the test body before its first assert, in
evaluation order (an inner call closes first). A call is resolved by the test file's imports:

- a name defined in the test file, or imported from anything but the code's own packages (a test
  helper, the stdlib, a library), is never the act, even when a function of the same name exists
- `mod.f(...)` and `Class.f(...)` resolve to exactly `file::f` / `file::Class.f`
- `x.f(...)` on an object of unknown type names a method; it counts only when exactly one method `f`
  exists in the code (ambiguity resolves to nothing, never to a guess)
- when that call is a read-back (`read`, `get`, ...) and an earlier call changes state, the earlier call is the act
- no call before the assert: the first assert's own calls, then the whole body
- a test acting only through a helper resolves to nothing

Static: no coverage run, so a function the test never executes can still be named. The a2kay original
(scripts/lineage/build.py) intersected with per-test coverage; that stays a caller's concern.
"""

from __future__ import annotations

import ast
import collections
from dataclasses import dataclass
from pathlib import Path

READ_NAMES = frozenset({"read", "get", "get_node", "outgoing", "incoming", "list", "latest", "load", "query"})


@dataclass(frozen=True)
class Call:
    """One call in a test body, resolved to the code functions it can name."""

    line: int
    col: int
    end: tuple[int, int]  # where the call closes: inner calls close first, so this is evaluation order
    name: str
    keys: frozenset[str]  # exact `file::qual` keys, from the test file's imports
    method: bool  # `x.name(...)` on an object of unknown type: any code method `*.name`


@dataclass
class Body:
    calls: list[Call]
    first_assert: tuple[int, int] | None  # (start, end) lines of the first assert, if any


def _module_file(root: Path, src: str, dotted: str) -> str | None:
    rel = Path(src, *dotted.split("."))
    for cand in (rel.with_suffix(".py"), rel / "__init__.py"):
        if (root / cand).exists():
            return cand.as_posix()
    return None


def _is_code(dotted: str, packages: list[str]) -> bool:
    return dotted.split(".", maxsplit=1)[0] in packages


_Bindings = tuple[dict[str, str], dict[str, tuple[str, str]], set[str]]


def _bindings(root: Path, src: str, packages: list[str], tree: ast.Module) -> _Bindings:
    """The test module's names: code modules by alias, code objects by alias, and names that are not code."""
    modules: dict[str, str] = {}
    objects: dict[str, tuple[str, str]] = {}
    local: set[str] = set()
    for n in ast.walk(tree):
        if isinstance(n, ast.Import):
            for a in n.names:
                f = _module_file(root, src, a.name) if _is_code(a.name, packages) else None
                if f and a.asname:
                    modules[a.asname] = f
        elif isinstance(n, ast.ImportFrom):
            code = n.level == 0 and _is_code(n.module or "", packages)
            for a in n.names:
                alias = a.asname or a.name
                if not code:
                    local.add(alias)  # tests' own helpers, the stdlib, libraries
                    continue
                sub = _module_file(root, src, f"{n.module}.{a.name}")
                if sub:
                    modules[alias] = sub
                else:
                    objects[alias] = (_module_file(root, src, n.module or "") or "", a.name)
    for n in tree.body:
        if isinstance(n, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
            local.add(n.name)
        elif isinstance(n, ast.Assign):
            local.update(t.id for t in n.targets if isinstance(t, ast.Name))
    return modules, objects, local


def _names(  # noqa: PLR0911 — one return per callee form
    f: ast.expr, modules: dict[str, str], objects: dict[str, tuple[str, str]], local: set[str]
) -> tuple[str, frozenset[str], bool] | None:
    """(name, exact code keys, is-a-method-guess) for a callee, or None when it is never code."""
    if isinstance(f, ast.Name):
        if f.id in local or f.id not in objects:
            return None
        file, name = objects[f.id]
        return name, frozenset({f"{file}::{name}"}), False
    if not isinstance(f, ast.Attribute):
        return None
    v = f.value
    if isinstance(v, ast.Name) and v.id in modules:
        return f.attr, frozenset({f"{modules[v.id]}::{f.attr}"}), False
    if isinstance(v, ast.Name) and v.id in objects:
        file, cls = objects[v.id]
        return f.attr, frozenset({f"{file}::{cls}.{f.attr}"}), False
    if isinstance(v, ast.Name) and v.id in local:
        return None  # a method of a test-local double
    return f.attr, frozenset(), True


def bodies_of_tests(root: Path, tests: str, src: str, packages: list[str]) -> dict[str, Body]:
    """Test id (`path::[Class::]name`) -> its resolvable calls in evaluation order, and where its first assert is."""
    out: dict[str, Body] = {}
    for p in sorted((root / tests).rglob("test_*.py")):
        rel = p.relative_to(root).as_posix()
        tree = ast.parse(p.read_text(encoding="utf-8"))
        b = _bindings(root, src, packages, tree)

        def visit(body: list[ast.stmt], prefix: str, rel: str = rel, b: _Bindings = b) -> None:
            for n in body:
                if isinstance(n, ast.ClassDef):
                    visit(n.body, f"{prefix}{n.name}::")
                elif isinstance(n, ast.FunctionDef | ast.AsyncFunctionDef) and n.name.startswith("test"):
                    calls = []
                    for x in ast.walk(n):
                        named = _names(x.func, *b) if isinstance(x, ast.Call) else None
                        if named and isinstance(x, ast.Call):
                            end = (x.end_lineno or x.lineno, x.end_col_offset or 0)
                            calls.append(Call(x.lineno, x.col_offset, end, *named))
                    asserts = sorted((a.lineno, a.end_lineno or a.lineno) for a in ast.walk(n) if isinstance(a, ast.Assert))
                    calls.sort(key=lambda c: (c.end, c.line, c.col))
                    out[f"{rel}::{prefix}{n.name}"] = Body(calls, asserts[0] if asserts else None)

        visit(tree.body, "")
    return out


def act_target(body: Body, fns: set[str] | frozenset[str], read_names: frozenset[str] = READ_NAMES) -> str | None:
    """The function key the test acts on, among `fns` (every `file::qual` of the code)."""
    methods: dict[str, list[str]] = collections.defaultdict(list)
    for key in fns:
        qual = key.split("::", 1)[1]
        if "." in qual:
            methods[qual.rsplit(".", 1)[-1]].append(key)

    def hit(c: Call) -> str | None:
        keys = [k for k in c.keys if k in fns]
        if not keys and c.method and len(methods.get(c.name, ())) == 1:
            keys = methods[c.name]
        return min(keys) if keys else None

    fa = body.first_assert
    phases = [body.calls]
    if fa:
        phases = [[c for c in body.calls if c.line < fa[0]], [c for c in body.calls if c.line <= fa[1]], body.calls]
    for calls in phases:
        resolved = [(c, k) for c in calls for k in [hit(c)] if k]
        if not resolved:
            continue
        last, key = resolved[-1]
        if last.name in read_names:
            writes = [k for c, k in resolved[:-1] if c.name not in read_names and "." in k.split("::", 1)[1]]
            if writes:
                return writes[-1]
        return key
    return None
