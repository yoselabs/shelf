from __future__ import annotations

import ast
from datetime import date

DEBT_UNTIL = date(2027, 3, 31)


def qualnames(tree: ast.Module) -> dict[ast.AST, str]:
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
