from __future__ import annotations

import sys
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pathlib import Path

__all__ = ["argv"]


def argv(tool: str, at: Path) -> list[str]:  # noqa: ARG001
    return [sys.executable, "-m", tool]
