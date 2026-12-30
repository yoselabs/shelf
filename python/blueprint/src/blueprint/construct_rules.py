from __future__ import annotations

import ast
import base64
import json
import sys
import warnings
from collections import Counter
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import TYPE_CHECKING, assert_never

from blueprint.tools import test_marks

if TYPE_CHECKING:
    from collections.abc import Iterable, Iterator

Key = tuple[str, str]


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
    def __init__(self, nodes: Iterable[ast.AST]) -> None:
        self.bound: dict[str, str] = {}
        for node in nodes:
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


@dataclass(frozen=True)
class InvalidAnnotation:
    error: SyntaxError | ValueError


def _annotation(text: str) -> ast.expr | InvalidAnnotation:
    try:
        return ast.parse(text, mode="eval").body
    except (SyntaxError, ValueError) as error:
        return InvalidAnnotation(error)


def _annotations(nodes: Iterable[ast.AST]) -> Iterator[ast.expr]:
    for node in nodes:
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
                    match _annotation(part.value):
                        case ast.expr() as parsed:
                            yield parsed
                        case InvalidAnnotation():
                            continue
                        case other:
                            assert_never(other)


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
    nodes = list(ast.walk(tree))
    names, test, out = _Names(nodes), _is_test(path), list[str]()
    quoted = [part for expr in _annotations(nodes) for part in ast.walk(expr)]
    for node in [*nodes, *quoted]:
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


def counted(path: str, data: bytes, own: frozenset[str]) -> Counter[Key]:
    text = data.decode("utf-8-sig", errors="replace")  # lossy-ok: detect
    return Counter((rule, path) for rule in rules(path, text, own))


def answer() -> None:
    asked = json.load(sys.stdin)
    out: Counter[Key] = Counter()
    for path, data in asked["files"]:
        out += counted(path, base64.b64decode(data), frozenset(asked["own"]))
    sys.stdout.write(json.dumps([[rule, path, n] for (rule, path), n in out.items()]))
