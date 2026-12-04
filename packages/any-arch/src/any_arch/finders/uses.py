"""Finders for "who may use this": imports of a module and calls of a dotted name, keyed by the file that does it."""

from __future__ import annotations

import ast
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable

    from any_arch.rule import Hit
    from any_arch.source import Source


def imports_of(*modules: str) -> Callable[[Source], Iterable[Hit]]:
    """A finder for each import of one of `modules` (or a submodule of it); the key is the importing file, `rel`."""

    def hit(name: str) -> bool:
        return any(name == module or name.startswith(f"{module}.") for module in modules)

    def find(source: Source) -> Iterable[Hit]:
        for node in ast.walk(source.tree):
            names = [alias.name for alias in node.names] if isinstance(node, ast.Import) else []
            if isinstance(node, ast.ImportFrom) and not node.level:
                names.append(node.module or "")
            if any(hit(name) for name in names):
                yield source.rel, node.lineno

    return find


def calls_of(*names: str) -> Callable[[Source], Iterable[Hit]]:
    """A finder for each call whose callee reads exactly as one of `names` (`os.killpg`, `signal.signal`); the key is the file."""
    wanted = frozenset(names)

    def find(source: Source) -> Iterable[Hit]:
        for node in ast.walk(source.tree):
            if isinstance(node, ast.Call) and ast.unparse(node.func) in wanted:
                yield source.rel, node.lineno

    return find
