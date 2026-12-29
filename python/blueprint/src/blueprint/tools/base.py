from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path


@dataclass(frozen=True)
class Hider:
    kind: str
    subject: str


@dataclass(frozen=True)
class Covered:
    tool: str
    folder: str
    paths: tuple[str, ...]


@dataclass(frozen=True)
class At:
    repo: Path
    folder: str
    tool: dict[str, object]


@dataclass(frozen=True)
class Tool:
    id: str
    language: str
    header: str
    hidden: Callable[[At], list[Hider]]
