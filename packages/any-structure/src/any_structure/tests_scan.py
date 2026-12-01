"""Which test files import which module: an AST scan of `import` statements, module- and function-level alike (static, not coverage)."""

from __future__ import annotations

import ast
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Iterable
    from pathlib import Path


def scan(test_dirs: Iterable[Path]) -> tuple[dict[str, list[str]], list[str]]:
    """`(module -> sorted test files importing it, test files that did not parse)`; paths are relative to each directory's parent."""
    importers: dict[str, set[str]] = {}
    unparsed: list[str] = []
    for directory in test_dirs:
        for path in sorted(directory.rglob("*.py")):
            shown = path.relative_to(directory.parent).as_posix()
            try:
                tree = ast.parse(path.read_text(encoding="utf-8"))
            except (SyntaxError, UnicodeDecodeError):
                unparsed.append(shown)
                continue
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    names = [alias.name for alias in node.names]
                elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
                    names = [node.module, *(f"{node.module}.{alias.name}" for alias in node.names)]
                else:
                    continue
                for name in names:
                    importers.setdefault(name, set()).add(shown)
    return {name: sorted(files) for name, files in sorted(importers.items())}, sorted(unparsed)
