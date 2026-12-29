from __future__ import annotations

import ast
from collections import defaultdict
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable

    from any_arch.rule import Hit
    from any_arch.source import Source

MIN_REPEATS = 3


def _excluded(tree: ast.Module) -> set[ast.Constant]:
    skipped: set[ast.Constant] = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and node.body:
            first = node.body[0]
            if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant) and isinstance(first.value.value, str):
                skipped.add(first.value)
        if isinstance(node, ast.JoinedStr):
            skipped.update(value for value in node.values if isinstance(value, ast.Constant))
    return skipped


def repeated_literals(min_repeats: int = MIN_REPEATS) -> Callable[[Source], Iterable[Hit]]:

    def find(source: Source) -> Iterable[Hit]:
        skipped = _excluded(source.tree)
        lines: dict[str, list[int]] = defaultdict(list)
        for node in ast.walk(source.tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str) and node not in skipped:
                lines[node.value].append(node.lineno)
        for value, where in sorted(lines.items()):
            if len(where) >= min_repeats:
                yield from ((f"{source.rel}::{value!r}", line) for line in sorted(where))

    return find
