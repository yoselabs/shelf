from __future__ import annotations

from typing import TYPE_CHECKING

from blueprint.fixes.shelf_dependency import add_shelf_dependency

if TYPE_CHECKING:
    from blueprint.fix import Fix
    from blueprint.model import Context


def add_any_dev(ctx: Context) -> Fix | None:
    return add_shelf_dependency(ctx, "any-dev")
