"""Where the blueprint's rendered files live in a repo: `.config/blueprint/` (ADR 0035), `.blueprint/` before it.

One constant for every reader. The engine writes only `FOLDER`; it reads `FOLDER` first and `LEGACY` second, only while repos on older
pins move (the audit row `layout.blueprint-parts-in-config` fails a repo still on `LEGACY`).
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pathlib import Path

FOLDER = ".config/blueprint"
LEGACY = ".blueprint"
STEP_INPUTS = "step-inputs.toml"
REPORTS = f"{FOLDER}/reports"


def present(repo: Path) -> str:
    """The folder this repo's parts are in: `FOLDER`, or `LEGACY` when only that one exists."""
    return LEGACY if not (repo / FOLDER).is_dir() and (repo / LEGACY).is_dir() else FOLDER
