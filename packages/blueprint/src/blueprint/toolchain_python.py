"""The Python stack's toolchain: every tool runs as `<this interpreter> -m <module>`.

The one place that names the interpreter. Moving the tools out of the repo's lock (an engine environment) is a change to `argv` here.
"""

from __future__ import annotations

import sys
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pathlib import Path

__all__ = ["TOOLCHAIN", "PythonToolchain"]

_MODULES = {"codespell": "codespell_lib"}  # tools whose importable module is not their name


class PythonToolchain:
    """`Toolchain` for the Python stack (`blueprint.toolchain`)."""

    def argv(self, tool: str, at: Path) -> list[str]:  # noqa: ARG002 (every folder shares today's interpreter)
        return [sys.executable, "-m", _MODULES.get(tool, tool)]


TOOLCHAIN = PythonToolchain()
