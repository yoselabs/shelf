"""Shared agent-doc repository setup and drift projection."""

from __future__ import annotations

from typing import TYPE_CHECKING

from blueprint import render

if TYPE_CHECKING:
    from pathlib import Path

BEGIN, END = "<!-- blueprint:begin -->", "<!-- blueprint:end -->"
LEGACY_HEADER = "<!-- rendered by `blueprint gate render`: never edit -->\n"
LEGACY_DRIFT = "legacy header, cannot tell an edit from an update; reconcile then render"
EDITED = "edited by hand since it was rendered; reconcile it (move its text to AGENTS.md or [agents]) then delete the file and render again"
VALUES = """[agents]
scenario_dir = "tests/features/"
unit_dir = "tests/"
architecture_dir = "tests/"
layer_config = "[tool.importlinter] in pyproject.toml"
hot_files = "uv.lock"
core = "src/core"
"""


def agent_repo(root: Path, *, values: str = VALUES) -> Path:
    (root / "AGENTS.md").write_text(f"# AGENTS.md\n\n{BEGIN}\n{END}\n")
    (root / ".config").mkdir()
    (root / ".config/blueprint.toml").write_text(values)
    return root


def agent_lines(root: Path) -> list[str]:
    return [line for line in render.drift(root) if "docs/agents/" in line]
