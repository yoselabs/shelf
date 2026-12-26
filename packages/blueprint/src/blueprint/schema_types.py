from __future__ import annotations

import ast
import warnings
from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Iterator, Mapping, Sequence

_KEPT = frozenset({"BaseModel", "BaseSettings"})
_REFUSED = frozenset({"Enum", "IntEnum", "StrEnum", "ReprEnum", "Flag", "IntFlag", "TypedDict"})
_DECORATOR = "dataclass"
_TRANSFORM = "dataclass_transform"


@dataclass(frozen=True)
class _Class:
    name: str
    bases: frozenset[str]
    decorators: frozenset[str]
    line: int | None


def last_name(node: ast.expr) -> str:
    while isinstance(node, ast.Call | ast.Subscript):
        node = node.func if isinstance(node, ast.Call) else node.value
    if isinstance(node, ast.Attribute):
        return node.attr
    return node.id if isinstance(node, ast.Name) else ""


def _docstring_line(node: ast.ClassDef) -> int | None:
    first = node.body[0]
    said = isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant) and isinstance(first.value.value, str)
    return first.lineno if said else None


def _declarations(tree: ast.Module) -> Iterator[_Class | str]:
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef):
            decorators = frozenset(map(last_name, node.decorator_list))
            yield _Class(node.name, frozenset(map(last_name, node.bases)), decorators, _docstring_line(node))
        elif isinstance(node, ast.FunctionDef) and _TRANSFORM in map(last_name, node.decorator_list):
            yield node.name


def _descendants(found: Sequence[_Class], roots: frozenset[str]) -> frozenset[str]:
    names = set(roots)
    while grown := {c.name for c in found if c.bases & names} - names:
        names |= grown
    return frozenset(names)


Place = tuple[str, int]
_BUILDERS = frozenset(
    {
        "apischema",
        "attrs",
        "cattrs",
        "dataclasses_json",
        "fastapi",
        "fastmcp",
        "litestar",
        "marshmallow_dataclass",
        "mcp",
        "msgspec",
        "pydantic",
        "pydantic_ai",
        "pydantic_settings",
        "strawberry",
    }
)
_READERS = frozenset({"__doc__", "getdoc"})


def _publishes(node: ast.AST) -> bool:
    if isinstance(node, ast.Import):
        return any(a.name.partition(".")[0] in _BUILDERS for a in node.names)
    if isinstance(node, ast.ImportFrom):
        return (node.module or "").partition(".")[0] in _BUILDERS or any(a.name in _READERS for a in node.names)
    return isinstance(node, ast.Attribute) and node.attr in _READERS


def publishes_records(sources: Mapping[str, bytes]) -> bool:
    for data in sources.values():
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", SyntaxWarning)
                tree = ast.parse(data)
        except (SyntaxError, ValueError):
            return True
        if any(map(_publishes, ast.walk(tree))):
            return True
    return False


def docstrings_of(sources: Mapping[str, bytes]) -> tuple[frozenset[Place], frozenset[Place], frozenset[str]]:
    declared: dict[str, list[_Class | str]] = {}
    unread: set[str] = set()
    for path, data in sources.items():
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", SyntaxWarning)
                declared[path] = list(_declarations(ast.parse(data)))
        except (SyntaxError, ValueError):
            unread.add(path)
    read = {path: [c for c in found if isinstance(c, _Class)] for path, found in declared.items()}
    every = [c for found in read.values() for c in found]
    decorators = frozenset({_DECORATOR, *(n for found in declared.values() for n in found if isinstance(n, str))})
    kept = _descendants(every, _KEPT)
    refused = _descendants(every, _REFUSED | {c.name for c in every if c.decorators & decorators})
    published: set[Place] = set()
    held: set[Place] = set()
    for path, found in read.items():
        for c in found:
            if c.line is None:
                continue
            if c.bases & kept:
                published.add((path, c.line))
            elif c.decorators & decorators or c.bases & refused:
                held.add((path, c.line))
    return frozenset(published), frozenset(held), frozenset(unread)
