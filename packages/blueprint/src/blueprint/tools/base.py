"""The shape of a tool the standard binds: what it is, which language it serves, and what it can say about a repo."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path


@dataclass(frozen=True)
class Hider:
    """One thing that keeps files out of a gate: what kind it is and the subject an allow key matches."""

    kind: str
    subject: str


@dataclass(frozen=True)
class Covered:
    """What a fix newly put inside a tool's reach: the tool, the folder it runs in, and the paths (relative to that folder)."""

    tool: str
    folder: str
    paths: tuple[str, ...]


@dataclass(frozen=True)
class At:
    """Where a tool is read: the repo, the folder the tool runs in, and that folder's pyproject `[tool]` table (empty for node)."""

    repo: Path
    folder: str
    tool: dict[str, object]


@dataclass(frozen=True)
class Tool:
    """A tool's facts as literals, plus the methods that need the repo. The first fact that needs a condition becomes a method."""

    id: str
    language: str
    header: str  # a regex: the comment text that turns this tool off for a whole file
    hidden: Callable[[At], list[Hider]]  # what keeps files out of this tool's gate
