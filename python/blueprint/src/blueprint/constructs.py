from __future__ import annotations

import ast
import base64
import json
import subprocess
import sys
import warnings
from collections import Counter
from pathlib import Path, PurePosixPath
from typing import TYPE_CHECKING

from blueprint import code_files, escape_scan
from blueprint.tools import test_marks, uv_interpreter

if TYPE_CHECKING:
    from collections.abc import Iterable, Iterator

    from blueprint.escape_scan import Key

RECORD = ".config/constructs.json"
_NAMED = 3
_TIMEOUT = 300.0
_WORKER = "import sys; sys.path.insert(0, sys.argv[1]); from blueprint import constructs; constructs.answer()"
RULES = ("broad-except", "suppress-broad", "cast", "any", "test-skip", "test-xfail", "patch-own")
_BROAD = frozenset({"Exception", "BaseException", "builtins.Exception", "builtins.BaseException"})
_PATCHERS = frozenset(
    f"{root}.{name}" for root in ("unittest.mock", "mock") for name in ("patch", "patch.object", "patch.dict", "patch.multiple")
)
_MOCKER = frozenset({"mocker.patch", "mocker.patch.object", "mocker.patch.dict", "mocker.patch.multiple"})
_SETATTR = frozenset({"monkeypatch.setattr", "monkeypatch.delattr"})


def _is_test(path: str) -> bool:
    name = PurePosixPath(path).name
    return "tests" in PurePosixPath(path).parts[:-1] or name.startswith("test_") or name == "conftest.py"


class _Names:
    def __init__(self, tree: ast.Module) -> None:
        self.bound: dict[str, str] = {}
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    local = alias.asname or alias.name.partition(".")[0]
                    self.bound[local] = alias.name if alias.asname else local
            elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
                for alias in node.names:
                    self.bound[alias.asname or alias.name] = f"{node.module}.{alias.name}"

    def dotted(self, node: ast.expr) -> str:
        parts: list[str] = []
        while isinstance(node, ast.Attribute):
            parts.append(node.attr)
            node = node.value
        if not isinstance(node, ast.Name):
            return ""
        return ".".join([self.bound.get(node.id, node.id), *reversed(parts)])


def _annotations(tree: ast.Module) -> Iterator[ast.expr]:
    for node in ast.walk(tree):
        found: list[ast.expr | None] = []
        if isinstance(node, ast.arg):
            found = [node.annotation]
        elif isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
            found = [node.returns]
        elif isinstance(node, ast.AnnAssign):
            found = [node.annotation]
        for annotation in found:
            for part in ast.walk(annotation) if annotation else ():
                if isinstance(part, ast.Constant) and isinstance(part.value, str):
                    try:
                        yield ast.parse(part.value, mode="eval").body
                    except (SyntaxError, ValueError):
                        continue


def _broad(names: _Names, node: ast.expr | None) -> bool:
    if isinstance(node, ast.Tuple):
        return any(_broad(names, item) for item in node.elts)
    return node is None or names.dotted(node) in _BROAD


def _own_target(names: _Names, node: ast.expr, own: frozenset[str]) -> bool:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value.partition(".")[0] in own
    while isinstance(node, ast.Call):
        node = node.func
    return names.dotted(node).partition(".")[0] in own


def _calls(names: _Names, node: ast.Call, own: frozenset[str], *, test: bool) -> Iterator[str]:
    called = names.dotted(node.func)
    if called == "contextlib.suppress" and any(_broad(names, a) for a in node.args):
        yield "suppress-broad"
    elif called in {"typing.cast", "typing_extensions.cast"}:
        yield "cast"
    elif test and node.args and called in _PATCHERS | _MOCKER | _SETATTR and _own_target(names, node.args[0], own):
        yield "patch-own"


def _marks(called: str) -> Iterator[str]:
    if called in test_marks.SKIPS:
        yield "test-skip"
    elif called in test_marks.XFAILS:
        yield "test-xfail"


def rules(path: str, text: str, own: frozenset[str]) -> list[str]:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", SyntaxWarning)
        tree = ast.parse(text)
    names, test, out = _Names(tree), _is_test(path), list[str]()
    quoted = [part for expr in _annotations(tree) for part in ast.walk(expr)]
    for node in [*ast.walk(tree), *quoted]:
        if isinstance(node, ast.ExceptHandler) and _broad(names, node.type):
            out.append("broad-except")
        elif isinstance(node, ast.Call):
            out += _calls(names, node, own, test=test)
        if isinstance(node, ast.Name | ast.Attribute) and isinstance(node.ctx, ast.Load):
            dotted = names.dotted(node)
            if dotted in {"typing.Any", "typing_extensions.Any"}:
                out.append("any")
            out += _marks(dotted)
    return out


def own_packages(paths: Iterable[str]) -> frozenset[str]:
    folders = {PurePosixPath(p).parent for p in paths if PurePosixPath(p).name == "__init__.py"}
    tops = {f.name for f in folders if f.parent not in folders}
    return frozenset(tops - {"tests", "test", ""})


def _python_files(repo: Path) -> list[str]:
    files = code_files.listed(repo, code_files.PYTHON)
    if files is None:
        message = "git cannot list the files of this repository"
        raise ValueError(message)
    return files


def _constructs_in(path: str, data: bytes, own: frozenset[str]) -> Counter[Key]:
    text = data.decode("utf-8-sig", errors="replace")  # lossy-ok: detect
    return Counter((rule, path) for rule in rules(path, text, own))


def _judged_by_the_target(repo: Path, files: list[tuple[str, bytes]], own: frozenset[str]) -> Counter[Key]:
    names = ", ".join(path for path, _ in files[:_NAMED])
    refused = f"cannot count the constructs of {names}: this Python does not parse it"
    interpreter = uv_interpreter.of_the_repo(repo, refused)
    asked = json.dumps({"own": sorted(own), "files": [[path, base64.b64encode(data).decode()] for path, data in files]})
    done = subprocess.run(
        [interpreter.path, "-I", "-c", _WORKER, str(Path(__file__).parents[1])],
        input=asked,
        capture_output=True,
        text=True,
        check=False,
        timeout=_TIMEOUT,
    )
    if done.returncode:
        message = f"{refused}, and neither does {interpreter.version}: {done.stderr.strip().splitlines()[-1:]}"
        raise ValueError(message)
    return Counter({(rule, path): n for rule, path, n in json.loads(done.stdout)})


def answer() -> None:
    asked = json.load(sys.stdin)
    out: Counter[Key] = Counter()
    for path, data in asked["files"]:
        out += _constructs_in(path, base64.b64decode(data), frozenset(asked["own"]))
    sys.stdout.write(json.dumps([[rule, path, n] for (rule, path), n in out.items()]))


def _tallied(repo: Path, files: Iterable[tuple[str, bytes]], own: frozenset[str]) -> Counter[Key]:
    out: Counter[Key] = Counter()
    unparsed: list[tuple[str, bytes]] = []
    for path, data in files:
        try:
            out += _constructs_in(path, data, own)
        except (SyntaxError, ValueError):
            unparsed.append((path, data))
    return out + _judged_by_the_target(repo, unparsed, own) if unparsed else out


def measure(repo: Path) -> Counter[Key]:
    files = _python_files(repo)
    return _tallied(repo, ((path, (repo / path).read_bytes()) for path in files), own_packages(files))


def at_commit(repo: Path, commit: str, paths: Iterable[str]) -> Counter[Key]:
    own = own_packages(_python_files(repo))
    return _tallied(repo, escape_scan.blobs(repo, commit, paths), own)
