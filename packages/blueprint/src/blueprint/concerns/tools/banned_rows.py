"""`tools.<family>`: registers one audit row per family of `banned_tools.toml`, with the fix of the families that have one."""

from __future__ import annotations

from typing import TYPE_CHECKING

from blueprint.concerns.tools import banned
from blueprint.model import check

if TYPE_CHECKING:
    from blueprint.model import Context, Finding, Profile


def _register(family: banned.Family) -> None:
    def applies(profile: Profile) -> bool:
        return "*" in family.stacks or any(s in family.stacks for s in profile.stacks)

    applies.__doc__ = "any repo" if "*" in family.stacks else f"the repo has a {' or '.join(family.stacks)} stack"

    def run(ctx: Context) -> Finding:
        return banned.judge(ctx, family)

    run.__doc__ = family.statement
    check(f"tools.{family.id}", family.statement, applies=applies, fix=family.fix_ref or None)(run)


for _family in banned.families():
    _register(_family)
