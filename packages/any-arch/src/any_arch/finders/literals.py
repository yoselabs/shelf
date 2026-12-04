"""The finder for a string literal spelled again and again in one module: three of the same executable string want a constant."""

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
    """Docstrings and the text parts of f-strings: prose, not a value the code compares or sends."""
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
    """A finder for each `str` literal that one file spells `min_repeats` times or more; one hit per spelling.

    The key is `<path>::<repr of the decoded value>`, so a row says which file repeats which text and, with a count, how often.
    Docstrings, f-string text, bytes and comments are not counted; `'sa' 'me'` and `'s\\x61me'` are the one value `same`.
    """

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
