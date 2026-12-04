"""Helpers the checks and the page rules share."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pathlib import Path


def rel(static_dir: Path, path: Path) -> str:
    return path.relative_to(static_dir).as_posix()


def missing_dir(static_dir: Path) -> list[str]:
    return [] if static_dir.is_dir() else [f"{static_dir}: not a directory"]
