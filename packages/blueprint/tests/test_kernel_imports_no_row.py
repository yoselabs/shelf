"""The kernel (the modules every row reads through) imports no row: the arrow points from `concerns` into the kernel (shelf-caap.2)."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

SRC = Path(__file__).parents[1] / "src" / "blueprint"
KERNEL = (
    "facts",
    "config",
    "model",
    "model_types",
    "model_registry",
    "model_walk",
    "console_scripts",
    "sops_files",
    "cli_args",
    "config_table",
)


def _imports(module: str) -> set[str]:
    """Every dotted name the module imports, in function bodies too."""
    found: set[str] = set()
    for node in ast.walk(ast.parse((SRC / f"{module}.py").read_text(encoding="utf-8"))):
        if isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            found.add(node.module)
            found.update(f"{node.module}.{alias.name}" for alias in node.names)
        elif isinstance(node, ast.Import):
            found.update(alias.name for alias in node.names)
    return found


@pytest.mark.parametrize("module", KERNEL)
def test_a_kernel_module_imports_no_row(module: str) -> None:
    rows = sorted(name for name in _imports(module) if name.startswith("blueprint.concerns") or name == "blueprint.__main__")
    assert rows == []


def test_facts_does_not_reach_the_profile_module_by_a_late_import() -> None:
    assert "blueprint.profile" not in _imports("facts")
