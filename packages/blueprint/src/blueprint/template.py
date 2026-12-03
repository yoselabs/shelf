"""Where the shelf's agent-doc templates are: data of the any-knowledge package (ADR 0017).

Blueprint finds the folder without importing the package (the two are independent, an import-linter contract); `agents_block` and
`agents_docs` render from it.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

FOLDER = "docs/agents"


def templates_dir() -> Path | None:
    """The any-knowledge templates folder, or None when the package is not installed."""
    spec = importlib.util.find_spec("any_knowledge")
    if spec is None or not spec.origin:
        return None
    folder = Path(spec.origin).parent / "templates"
    return folder if folder.is_dir() else None
