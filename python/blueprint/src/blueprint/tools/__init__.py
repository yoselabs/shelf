from __future__ import annotations

from blueprint.stacks.node.tools import biome, typescript
from blueprint.tools import pyrefly, ruff
from blueprint.tools.base import At, Covered, Hider, Tool

__all__ = ["TOOLS", "At", "Covered", "Hider", "Tool", "serving"]

TOOLS: tuple[Tool, ...] = (ruff.TOOL, pyrefly.TOOL, biome.TOOL, typescript.TOOL)


def serving(language: str) -> list[Tool]:
    return [t for t in TOOLS if t.language == language]
