from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pathlib import Path

FOLDER = ".config/blueprint"
LEGACY = ".blueprint"
STEP_INPUTS = "step-inputs.toml"
REPORTS = f"{FOLDER}/reports"


def present(repo: Path) -> str:
    return LEGACY if not (repo / FOLDER).is_dir() and (repo / LEGACY).is_dir() else FOLDER
