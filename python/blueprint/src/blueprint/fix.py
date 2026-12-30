from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Callable


@dataclass(frozen=True)
class Fix:
    commands: list[list[str]] = field(default_factory=list)
    after: list[list[str]] = field(default_factory=list)
    edits: dict[str, Callable[[str], str]] = field(default_factory=dict)
    creates: dict[str, str] = field(default_factory=dict)
    deletes: list[str] = field(default_factory=list)
    command_files: list[str] = field(default_factory=list)
