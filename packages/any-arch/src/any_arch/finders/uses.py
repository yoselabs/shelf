from __future__ import annotations

import ast
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable

    from any_arch.rule import Hit
    from any_arch.source import Source


def imports_of(*modules: str) -> Callable[[Source], Iterable[Hit]]:

    def hit(name: str) -> bool:
        return any(name == module or name.startswith(f"{module}.") for module in modules)

    def find(source: Source) -> Iterable[Hit]:
        for node in ast.walk(source.tree):
            if isinstance(node, ast.Import) and any(hit(alias.name) for alias in node.names):
                yield source.rel, node.lineno
            if isinstance(node, ast.ImportFrom) and not node.level and hit(node.module or ""):
                yield source.rel, node.lineno

    return find


def calls_of(*names: str) -> Callable[[Source], Iterable[Hit]]:
    wanted = frozenset(names)

    def find(source: Source) -> Iterable[Hit]:
        for node in ast.walk(source.tree):
            if isinstance(node, ast.Call) and ast.unparse(node.func) in wanted:
                yield source.rel, node.lineno

    return find
