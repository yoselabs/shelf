"""Where the shelf's agent-doc templates are: data of the any-knowledge package (ADR 0017).

Blueprint finds the folder without importing the package (the two are independent, an import-linter contract); `agents_block` and
`agents_docs` render from it.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Iterable

FOLDER = "docs/agents"
UNAVAILABLE = (
    "agent-doc templates unavailable: any-knowledge is missing from this environment; "
    "run `uv sync --locked` and invoke `uv run blueprint` through the repo's pinned environment"
)


def templates_dir() -> Path | None:
    """The any-knowledge templates folder, or None when the package is not installed."""
    try:
        spec = importlib.util.find_spec("any_knowledge")
    except ModuleNotFoundError:
        return None
    if spec is None or not spec.origin:
        return None
    folder = Path(spec.origin).parent / "templates"
    return folder if folder.is_dir() else None


def require_templates(required: Iterable[str] = ()) -> Path:
    """The templates folder, raising when the package or any required file is missing."""
    folder = templates_dir()
    if folder is None:
        raise ModuleNotFoundError(UNAVAILABLE)
    if missing := sorted({name for name in required if not (folder / name).is_file()}):
        message = (
            f"agent-doc templates unavailable: any-knowledge is missing template file(s): {', '.join(missing)}; "
            "run `uv sync --locked` and invoke `uv run blueprint` through the repo's pinned environment"
        )
        raise ModuleNotFoundError(message)
    return folder
