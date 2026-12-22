"""What a row's fix is: the commands, edits and files a failing row would change. The row owns its fix; `apply` only runs it."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Callable


@dataclass(frozen=True)
class Fix:
    """Commands to run first; then `edits` (path -> text rewrite, read from disk after them), `creates`, `deletes`, then `after`."""

    commands: list[list[str]] = field(default_factory=list)
    after: list[list[str]] = field(default_factory=list)
    edits: dict[str, Callable[[str], str]] = field(default_factory=dict)
    creates: dict[str, str] = field(default_factory=dict)
    deletes: list[str] = field(default_factory=list)
