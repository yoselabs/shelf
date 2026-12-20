"""One module per tool blueprint binds: everything it knows about that tool lives in its module, as a `TOOL`.

A tool serves a language; the standard names one per requirement (ruff lints python, Biome lints node). Module by module the tool
knowledge now scattered over blueprint moves here, one capability at a time; `hidden` is the first.
"""

from __future__ import annotations

from blueprint.tools import biome, pyrefly, ruff, typescript
from blueprint.tools.base import At, Covered, Hider, Tool

__all__ = ["TOOLS", "At", "Covered", "Hider", "Tool", "serving"]

TOOLS: tuple[Tool, ...] = (ruff.TOOL, pyrefly.TOOL, biome.TOOL, typescript.TOOL)


def serving(language: str) -> list[Tool]:
    """The tools that serve `language`, in the order they are asked."""
    return [t for t in TOOLS if t.language == language]
