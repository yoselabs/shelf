"""Row keys finer than a file for arch tests: `path:Class.function`, so a file with an outcome and a debt gets two rows."""

from __future__ import annotations

import ast
from datetime import date

# The day every `debt:` row of the shelf's arch tests lapses. Past it the gate is red until each row is fixed or renewed
# with a reason it still stands; the date is one place, so renewing is a decision, not a drift.
# Set 2026-11-27 to 2026-12-27; renewed to 2027-03-31 by the owner ("Yes, 2027-03-31", 2026-12-04, shelf-g089) after the
# rows that could be fixed were fixed and the kept ones became `outcome:`. A rule may give its rows a date of its own.
DEBT_UNTIL = date(2027, 3, 31)


def qualnames(tree: ast.Module) -> dict[ast.AST, str]:
    """Each node -> the dotted names of the classes and functions around it (`Class.method`), or `<module>`."""
    names: dict[ast.AST, str] = {}

    def visit(node: ast.AST, prefix: str) -> None:
        for child in ast.iter_child_nodes(node):
            inner = prefix
            if isinstance(child, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
                inner = f"{prefix}.{child.name}" if prefix else child.name
            names[child] = inner or "<module>"
            visit(child, inner)

    visit(tree, "")
    return names
