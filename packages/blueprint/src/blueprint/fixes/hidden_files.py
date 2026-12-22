"""The fix of row `stack.hidden-files` (D2b): the edits `hidden_files_fix` computes, as a Fix."""

from __future__ import annotations

from typing import TYPE_CHECKING

from blueprint import hidden_files_fix
from blueprint.fix import Fix

if TYPE_CHECKING:
    from blueprint.model import Context


def widen_lint_coverage(ctx: Context) -> Fix | None:
    """Hidden files: Biome reads the code folders it missed, a ruff exclude the defaults already serve goes (D2b)."""
    found = hidden_files_fix.edits(ctx.repo)
    return Fix(edits=found) if found else None
