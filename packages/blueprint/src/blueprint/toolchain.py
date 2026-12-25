from __future__ import annotations

import importlib
from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from pathlib import Path

__all__ = ["Toolchain", "for_stack"]


class Toolchain(Protocol):
    def argv(self, tool: str, at: Path) -> list[str]: ...


def for_stack(stack: str) -> Toolchain:
    module = importlib.import_module(f"blueprint.toolchain_{stack}")
    toolchain: Toolchain = module.TOOLCHAIN
    return toolchain
