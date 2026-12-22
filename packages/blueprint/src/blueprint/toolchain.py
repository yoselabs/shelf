"""The toolchain seam: how a stack's tool (linter, test runner, coverage) is started for a service folder.

A gate step asks `argv(tool, at)` and runs the answer; it never names an interpreter or an environment. The Python stack answers with
`blueprint.concerns.python.toolchain`; a stack whose tools live elsewhere (an engine outside the lock) changes only that one implementation.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from pathlib import Path

__all__ = ["Toolchain"]


class Toolchain(Protocol):
    """Resolves a stack tool to the argv that runs it."""

    def argv(self, tool: str, at: Path) -> list[str]:
        """The command (no arguments yet) that runs `tool` for the service folder `at`; the caller appends its arguments."""
        ...
