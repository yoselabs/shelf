"""How this package starts pytest: the one place that names the interpreter (the Python half of blueprint's toolchain seam)."""

from __future__ import annotations

import sys
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pathlib import Path

__all__ = ["argv"]


def argv(tool: str, at: Path) -> list[str]:  # noqa: ARG001 (every folder shares today's interpreter)
    """The command that runs `tool` for the service folder `at`."""
    return [sys.executable, "-m", tool]
