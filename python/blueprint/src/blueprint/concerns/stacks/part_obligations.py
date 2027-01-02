from __future__ import annotations

from typing import TYPE_CHECKING

from blueprint.model import check_each
from blueprint.part_checks import obligations

if TYPE_CHECKING:
    from blueprint.model import Context, Sub


@check_each("stack.part-obligations", "each part has every check its stack owes", layer="stack")
def part_obligations(ctx: Context) -> list[Sub]:
    return obligations(ctx.repo, context=ctx)
