from __future__ import annotations

import ast
import json
import sys


def _is_main_guard(node: ast.stmt) -> bool:
    if not (isinstance(node, ast.If) and isinstance(node.test, ast.Compare) and isinstance(node.test.left, ast.Name)):
        return False
    return node.test.left.id == "__name__" and any(isinstance(c, ast.Constant) and c.value == "__main__" for c in node.test.comparators)


def _parses_arguments(tree: ast.Module) -> bool:
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            f = node.func
            if (isinstance(f, ast.Attribute) and f.attr == "ArgumentParser") or (isinstance(f, ast.Name) and f.id == "ArgumentParser"):
                return True
        elif (isinstance(node, ast.Import) and any(a.name.split(".")[0] in {"click", "typer"} for a in node.names)) or (
            isinstance(node, ast.ImportFrom) and (node.module or "").split(".")[0] in {"click", "typer"}
        ):
            return True
    return False


def direct(rel: str, text: str) -> bool:
    tree = ast.parse(text, filename=rel)
    return any(_is_main_guard(n) for n in tree.body) and _parses_arguments(tree)


def answer() -> None:
    sources: list[tuple[str, str]] = json.loads(sys.stdin.read())
    sys.stdout.write(json.dumps([rel for rel, text in sources if direct(rel, text)]))
