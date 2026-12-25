"""The constructs that excuse code instead of fixing it, counted per (construct, file) from the Python syntax tree (shelf-qoh5.10).

`stack.inline-escapes` holds them with the silencers' ledger, in `.config/constructs.json`: what the base commit held is frozen, the
number only falls, and one more needs the owner's `[[approval]]`. The construct is judged, never the wording around it.

A patch counts when its target is the repo's own code, in a test file: `monkeypatch.setattr/delattr`, `patch`, `patch.object`,
`patch.dict`, `patch.multiple`. Patching a third party, the environment or the standard library is faking a boundary and is free.
A file Python cannot parse counts nothing: ruff refuses it first.
"""

from __future__ import annotations

import ast
import warnings
from collections import Counter
from pathlib import PurePosixPath
from typing import TYPE_CHECKING

from blueprint import code_files, escape_scan

if TYPE_CHECKING:
    from collections.abc import Iterable, Iterator
    from pathlib import Path

    from blueprint.escape_scan import Key

RECORD = ".config/constructs.json"
RULES = ("broad-except", "suppress-broad", "cast", "any", "test-skip", "test-xfail", "patch-own")
_BROAD = frozenset({"Exception", "BaseException", "builtins.Exception", "builtins.BaseException"})
_SKIPS = frozenset(
    {
        "pytest.skip",
        "pytest.importorskip",
        "pytest.mark.skip",
        "pytest.mark.skipif",
        "unittest.skip",
        "unittest.skipIf",
        "unittest.skipUnless",
        "unittest.SkipTest",
    }
)
_XFAILS = frozenset({"pytest.xfail", "pytest.mark.xfail", "unittest.expectedFailure"})
_PATCHERS = frozenset(
    f"{root}.{name}" for root in ("unittest.mock", "mock") for name in ("patch", "patch.object", "patch.dict", "patch.multiple")
)
_MOCKER = frozenset({"mocker.patch", "mocker.patch.object", "mocker.patch.dict", "mocker.patch.multiple"})
_SETATTR = frozenset({"monkeypatch.setattr", "monkeypatch.delattr"})


def _is_test(path: str) -> bool:
    name = PurePosixPath(path).name
    return "tests" in PurePosixPath(path).parts[:-1] or name.startswith("test_") or name == "conftest.py"


class _Names:
    """What each local name stands for, from the file's own imports (function-level ones included)."""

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
        """`node` as the dotted name it refers to (`t.cast` -> `typing.cast`), or "" when it is no name."""
        parts: list[str] = []
        while isinstance(node, ast.Attribute):
            parts.append(node.attr)
            node = node.value
        if not isinstance(node, ast.Name):
            return ""
        return ".".join([self.bound.get(node.id, node.id), *reversed(parts)])


def _annotations(tree: ast.Module) -> Iterator[ast.expr]:
    """The expressions written as strings where an annotation goes, parsed."""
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
    while isinstance(node, ast.Call):  # `setattr(mine.client(), ...)` patches what our own call returned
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
    if called in _SKIPS:
        yield "test-skip"
    elif called in _XFAILS:
        yield "test-xfail"


def rules(path: str, text: str, own: frozenset[str]) -> list[str]:
    """One entry per counted construct of a Python file; `own` are the top-level names of the repo's own packages."""
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SyntaxWarning)  # the file's own escapes are ruff's to report
            tree = ast.parse(text)
    except (SyntaxError, ValueError):
        return []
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
    """The top-level import names of the repo's own code: each package at the top of its `__init__.py` chain, tests aside."""
    folders = {PurePosixPath(p).parent for p in paths if PurePosixPath(p).name == "__init__.py"}
    tops = {f.name for f in folders if f.parent not in folders}
    return frozenset(tops - {"tests", "test", ""})


def _counted(path: str, data: bytes, own: frozenset[str]) -> Counter[Key]:
    text = data.decode("utf-8-sig", errors="replace")  # lossy-ok: detect: only the syntax tree is read
    return Counter((rule, path) for rule in rules(path, text, own))


def _python(repo: Path) -> list[str]:
    files = code_files.listed(repo, code_files.PYTHON)
    if files is None:
        message = "git cannot list the files of this repository"
        raise ValueError(message)
    return files


def measure(repo: Path) -> Counter[Key]:
    """Every counted construct in the working tree."""
    files = _python(repo)
    own = own_packages(files)
    out: Counter[Key] = Counter()
    for path in files:
        out += _counted(path, (repo / path).read_bytes(), own)
    return out


def at_commit(repo: Path, commit: str, paths: Iterable[str]) -> Counter[Key]:
    """The counted constructs those paths held at `commit`."""
    own = own_packages(_python(repo))
    out: Counter[Key] = Counter()
    for path, data in escape_scan.blobs(repo, commit, paths):
        out += _counted(path, data, own)
    return out
