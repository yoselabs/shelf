"""No stack or tool name literal in blueprint's generic modules (audit 2026-12-22 section 7, refactor R1; bead shelf-caap.1).

`if stack == "node"` and `f"uv run {x}"` are import-invisible stack knowledge: a generic module that spells a stack or tool name
has not gone through the stack's seam. The whole-repo scan runs in the arch step (`tools/scan_rules`); only the planted checks live
here. The baseline rows are exact counts and only fall: a lower count fails as stale until the row is lowered.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from any_arch import plant

from tools.scan_rules import stack_literals

if TYPE_CHECKING:
    from pathlib import Path

_GENERIC = "packages/blueprint/src/blueprint/render.py"


def _plant(tmp_path: Path, source: str, path: str = _GENERIC) -> dict[str, list[int]]:
    return plant(stack_literals.STACK_LITERALS, tmp_path, source, path)


def test_a_planted_stack_and_tool_literal_is_found_once_per_string(tmp_path: Path) -> None:
    source = 'if stack == "node":\n    cmd = f"uv run {x}"\nname = "python-uv"\nother = "plain"\n'
    assert _plant(tmp_path, source) == {"render.py": [1, 2, 3]}


def test_a_clean_generic_module_is_not_reported(tmp_path: Path) -> None:
    assert _plant(tmp_path, 'label = "gate"\nvalue = "nodes are tree parts"\ndevice = "uvula"\n') == {}


def test_a_docstring_is_not_a_literal(tmp_path: Path) -> None:
    source = '"""Runs ruff and pytest."""\n\n\ndef run() -> None:\n    """uv sync."""\n'
    assert _plant(tmp_path, source) == {}


def test_stack_and_tool_modules_are_not_scanned(tmp_path: Path) -> None:
    source = 'cmd = "uv run ruff"\n'
    for owner in ("tools/ruff.py", "gate_py.py", "node_gate.py", "concerns/python/ruff_row.py", "concerns/uv/pins.py"):
        assert _plant(tmp_path, source, f"packages/blueprint/src/blueprint/{owner}") == {}


def test_other_packages_are_not_scanned(tmp_path: Path) -> None:
    assert _plant(tmp_path, 'cmd = "uv run"\n', "packages/gate-runner-python/src/x/mod.py") == {}
