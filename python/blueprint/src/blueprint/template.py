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
    try:
        spec = importlib.util.find_spec("any_knowledge")
    except ModuleNotFoundError as exc:
        raise ModuleNotFoundError(UNAVAILABLE) from exc
    if spec is None or not spec.origin:
        return None
    folder = Path(spec.origin).parent / "templates"
    return folder if folder.is_dir() else None


def require_templates(required: Iterable[str] = ()) -> Path:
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
    folder = templates_dir()
    return "none" if folder is None else _fingerprint(folder)
