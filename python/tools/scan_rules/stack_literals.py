from __future__ import annotations

import ast
import re
from typing import TYPE_CHECKING

from any_arch import Rule, rows

from tools.scan_rules.stack_literal_baseline import BASELINE

if TYPE_CHECKING:
    from collections.abc import Iterator

    from any_arch import Hit, Source

_PREFIX = "/src/blueprint/"
_NAMES = (
    "python", "uv", "ruff", "pytest", "pyrefly", "pyproject", "node", "npm", "pnpm", "vite", "biome", "eslint", "knip",
    "typescript", "dotnet", "cargo", "package.json", "import-linter", "importlinter",
)  # fmt: skip
_ALTERNATION = "|".join(re.escape(name) for name in _NAMES)
_TOKEN = re.compile(rf"(?<![A-Za-z0-9])(?:{_ALTERNATION})(?![A-Za-z0-9])")

_OWNER_PREFIXES = ("tools/", "design_rules/", "concerns/python/", "concerns/node/", "concerns/uv/", "concerns/frameworks/")
_OWNER_MODULES = frozenset(
    {
        "gate_py", "gate_test", "gate_units", "unit_runner", "gate_hook", "gate_fix", "dep_audit", "stdlib_shadow", "preset",
        "ruff_rules", "import_sort", "coverage_lint", "size", "pyproject_shape", "gate_types",
        "node_gate", "node_test", "node_audit", "node_openapi", "node_lint", "biome_format", "gate_js",
    }
)  # fmt: skip


def _is_owner(rel: str) -> bool:
    inner = rel.split(_PREFIX, 1)[-1]
    return inner.startswith(_OWNER_PREFIXES) or inner.removesuffix(".py") in _OWNER_MODULES


def _docstrings(tree: ast.Module) -> set[int]:
    found: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Module | ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef):
            first = node.body[0] if node.body else None
            if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant):
                found.add(id(first.value))
    return found


def _literals(source: Source) -> Iterator[Hit]:
    if source.package != "blueprint" or _PREFIX not in source.rel or _is_owner(source.rel):
        return
    skip = _docstrings(source.tree)
    for node in ast.walk(source.tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in skip and _TOKEN.search(node.value):
            yield source.rel.split(_PREFIX, 1)[1], node.lineno


STACK_LITERALS = Rule(
    "stack-literals",
    "a generic blueprint module names a stack or tool: use the stack's seam (audit 2026-12-22, R4 to R6), or lower the baseline",
    _literals,
    rows("baseline of 2026-12-22, shrink-only: cleared by refactors R4 (Toolchain), R5 (Step record), R6 (Stack seam)", *BASELINE.items()),
    scope=("{member}/src/blueprint/**/*.py",),
)
