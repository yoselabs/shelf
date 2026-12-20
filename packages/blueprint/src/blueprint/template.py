"""Where the shelf's agent-doc templates are: data of the any-knowledge package (ADR 0017).

Blueprint finds the folder without importing the package (the two are independent, an import-linter contract); `agents_block` and
`agents_docs` render from it.
"""

from __future__ import annotations

import functools
import hashlib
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
    except ModuleNotFoundError as exc:  # a broken import system, not an absent package: name it with its fix
        raise ModuleNotFoundError(UNAVAILABLE) from exc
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


@functools.cache
def _fingerprint(folder: Path) -> str:
    sha = hashlib.sha256()
    for path in sorted(p for p in folder.rglob("*") if p.is_file()):
        sha.update(path.relative_to(folder).as_posix().encode())
        sha.update(path.read_bytes())
    return sha.hexdigest()[:12]


def identity() -> str:
    """Which template set this engine renders from: a hash of the templates folder's files, `none` when the package is not installed.

    A plan's digest carries it, so approving a plan in one engine environment and applying it in another (a different or missing
    any-knowledge) is refused as a changed plan, never applied with other templates (shelf-nbmm.191)."""
    folder = templates_dir()
    return "none" if folder is None else _fingerprint(folder)
