from __future__ import annotations

from typing import TYPE_CHECKING

from any_arch import plant

from tools.scan_rules import stack_literals

if TYPE_CHECKING:
    from pathlib import Path

_GENERIC = "blueprint/src/blueprint/render.py"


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
    for owner in (
        "tools/ruff.py",
        "gate_py.py",
        "stacks/node/node_gate.py",
        "concerns/python/ruff_row.py",
        "concerns/uv/pins.py",
        "stacks/node/concerns/proxy_env.py",
        "stacks/example/rules.py",
    ):
        assert _plant(tmp_path, source, f"packages/blueprint/src/blueprint/{owner}") == {}


def test_other_packages_are_not_scanned(tmp_path: Path) -> None:
    assert _plant(tmp_path, 'cmd = "uv run"\n', "packages/gate-runner-python/src/x/mod.py") == {}
