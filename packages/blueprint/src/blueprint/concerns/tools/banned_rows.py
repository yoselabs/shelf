"""`tools.<family>`: registers one audit row per family of `banned_tools.toml`, with the fix of the families that have one."""

from __future__ import annotations

from typing import TYPE_CHECKING

from blueprint.concerns.tools import banned, banned_fix
from blueprint.model import check

if TYPE_CHECKING:
    from collections.abc import Callable

    from blueprint.fix import Fix
    from blueprint.model import Context, Finding, Profile

_FIX_BY_FAMILY: dict[str, Callable[[Context], Fix | None]] = {
    "biome-only": banned_fix.replace_with_biome,
    "prek-only": banned_fix.replace_with_prek,
}


def _register(family: banned.Family) -> None:
    def applies(profile: Profile) -> bool:
        return "*" in family.stacks or any(s in family.stacks for s in profile.stacks)

    applies.__doc__ = "any repo" if "*" in family.stacks else f"the repo has a {' or '.join(family.stacks)} stack"

    def run(ctx: Context) -> Finding:
        return banned.judge(ctx, family)

    run.__doc__ = family.statement
    check(f"tools.{family.id}", family.statement, applies=applies, fix=_FIX_BY_FAMILY.get(family.id))(run)


for _family in banned.families():
    _register(_family)
