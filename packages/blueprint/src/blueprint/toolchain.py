"""The toolchain seam: how a stack's tool (linter, test runner, coverage) is started for a service folder.

A gate step asks `for_stack(stack).argv(tool, at)` and runs the answer; it never names an interpreter or an environment.
The Python stack answers with `blueprint.toolchain_python`;
a stack whose tools live elsewhere (an engine outside the lock) changes only that one implementation.
"""

from __future__ import annotations

import importlib
from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from pathlib import Path

__all__ = ["Toolchain", "for_stack"]


class Toolchain(Protocol):
    """Resolves a stack tool to the argv that runs it."""

    def argv(self, tool: str, at: Path) -> list[str]:
        """The command (no arguments yet) that runs `tool` for the service folder `at`; the caller appends its arguments."""
        ...


def for_stack(stack: str) -> Toolchain:
    """The toolchain of `stack`: `TOOLCHAIN` of module `blueprint.toolchain_<stack>`, loaded on first ask (a new stack adds one)."""
    module = importlib.import_module(f"blueprint.toolchain_{stack}")
    toolchain: Toolchain = module.TOOLCHAIN
    return toolchain
