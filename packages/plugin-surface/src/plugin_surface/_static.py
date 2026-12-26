from __future__ import annotations

import ast
from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal

if TYPE_CHECKING:
    from pathlib import Path

Problem = Literal["unreadable", "unparsable", "missing", "not_literal", "not_mapping"]


@dataclass(frozen=True, slots=True)
class Described:
    path: Path
    declaration: dict[str, object] | None
    functions: frozenset[str]
    problem: Problem | None = None
    detail: str | None = None


def describe_directory(directory: Path, *, declaration: str, pattern: str = "*.py") -> list[Described]:
    if not directory.is_dir():
        return []
    return [describe_file(path, declaration=declaration) for path in sorted(directory.glob(pattern))]


def describe_file(path: Path, *, declaration: str) -> Described:
    try:
        source = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        return Described(path=path, declaration=None, functions=frozenset(), problem="unreadable", detail=str(exc))
    try:
        tree = ast.parse(source, filename=str(path))
    except (SyntaxError, ValueError) as exc:
        return Described(path=path, declaration=None, functions=frozenset(), problem="unparsable", detail=str(exc))

    functions = frozenset(node.name for node in tree.body if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef))
    value = _assigned_value(tree, declaration)
    if value is None:
        return Described(path=path, declaration=None, functions=functions, problem="missing")
    try:
        literal = ast.literal_eval(value)
    except (ValueError, TypeError, SyntaxError, MemoryError, RecursionError):
        return Described(path=path, declaration=None, functions=functions, problem="not_literal")
    if not isinstance(literal, dict):
        return Described(path=path, declaration=None, functions=functions, problem="not_mapping")
    return Described(path=path, declaration=literal, functions=functions)


def _assigned_value(tree: ast.Module, name: str) -> ast.expr | None:
    for node in tree.body:
        if isinstance(node, ast.Assign):
            targets, value = node.targets, node.value
        elif isinstance(node, ast.AnnAssign) and node.value is not None:
            targets, value = [node.target], node.value
        else:
            continue
        if any(isinstance(target, ast.Name) and target.id == name for target in targets):
            return value
    return None


__all__ = ("Described", "Problem", "describe_directory", "describe_file")
