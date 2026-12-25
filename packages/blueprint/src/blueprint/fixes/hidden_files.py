from __future__ import annotations

from typing import TYPE_CHECKING

from blueprint import hidden_files_fix
from blueprint.fix import Fix

if TYPE_CHECKING:
    from blueprint.model import Context


def widen_lint_coverage(ctx: Context) -> Fix | None:
    found = hidden_files_fix.edits(ctx.repo)
    return Fix(edits=found) if found else None
