"""Whether a package's tests test a function with Hypothesis: `given` is resolved through the imports, not matched by its name.

pytest-bdd has a decorator named `given` too, and the shelf uses it widely; only a test decorated by `hypothesis.given` counts.
`from hypothesis import given [as g]`, `import hypothesis [as h]` then `h.given` and `import hypothesis.strategies` then
`hypothesis.given` all resolve; the last import of a name wins, as at runtime.
"""

from __future__ import annotations

import ast
from typing import TYPE_CHECKING

from any_arch.source import sources

if TYPE_CHECKING:
    from pathlib import Path

    from any_arch import Source

TESTS_SCOPE = ("packages/*/tests/**/*.py",)
_GIVEN = {"hypothesis.given", "hypothesis.core.given"}


def _bindings(tree: ast.Module) -> dict[str, str]:
    """Local name -> the dotted name it was imported as, in source order, so a later import replaces an earlier one."""
    found: dict[str, str] = {}
    imports = [n for n in ast.walk(tree) if isinstance(n, ast.Import | ast.ImportFrom)]
    for node in sorted(imports, key=lambda n: (n.lineno, n.col_offset)):
        if isinstance(node, ast.Import):
            for alias in node.names:
                found[alias.asname or alias.name.split(".")[0]] = alias.name if alias.asname else alias.name.split(".")[0]
        elif node.module and not node.level:
            for alias in node.names:
                found[alias.asname or alias.name] = f"{node.module}.{alias.name}"
    return found


def _dotted(node: ast.expr, bound: dict[str, str]) -> str | None:
    if isinstance(node, ast.Name):
        return bound.get(node.id)
    if isinstance(node, ast.Attribute) and (head := _dotted(node.value, bound)) is not None:
        return f"{head}.{node.attr}"
    return None


def is_hypothesis_given(decorator: ast.expr, bound: dict[str, str]) -> bool:
    """Whether `decorator` (`@given(...)`, `@h.given(...)`) is Hypothesis's `given`."""
    target = decorator.func if isinstance(decorator, ast.Call) else decorator
    return _dotted(target, bound) in _GIVEN


def _named(node: ast.AST) -> set[str]:
    return {n.id for n in ast.walk(node) if isinstance(n, ast.Name)} | {n.attr for n in ast.walk(node) if isinstance(n, ast.Attribute)}


def names_under_given(tree: ast.Module) -> set[str]:
    """Every name that appears in a function (decorators included) that Hypothesis's `given` decorates."""
    bound = _bindings(tree)
    found: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef) and any(is_hypothesis_given(d, bound) for d in node.decorator_list):
            found |= _named(node)
    return found


def tested_names(root: Path, files: list[Source] | None = None) -> dict[str, set[str]]:
    """package -> the names its Hypothesis tests mention."""
    found: dict[str, set[str]] = {}
    for source in files if files is not None else sources(root, TESTS_SCOPE):
        if "hypothesis" in source.text:  # a file that never says the word cannot import it: skip its walk
            found.setdefault(source.package, set()).update(names_under_given(source.tree))
    return found
