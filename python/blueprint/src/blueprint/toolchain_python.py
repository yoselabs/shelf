from __future__ import annotations

import sys
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pathlib import Path

__all__ = ["TOOLCHAIN", "PythonToolchain"]

_MODULES = {"codespell": "codespell_lib"}


class PythonToolchain:
    def argv(self, tool: str, at: Path) -> list[str]:  # noqa: ARG002
        return [sys.executable, "-m", _MODULES.get(tool, tool)]


TOOLCHAIN = PythonToolchain()
