from __future__ import annotations

from typing import TYPE_CHECKING

from blueprint import image_updates
from blueprint.model import check, passing

if TYPE_CHECKING:
    from blueprint.model import Context, Finding


@check(
    "stack.images-current",
    "the audit lists image pins behind their registry; updates require the owner's yes",
    audit_only=True,
    layer="stack",
    applies=lambda p: bool({"dockerfile", "compose"} & set(p.stacks)),
    applies_when="the repository has Dockerfiles or Compose files",
)
def current(ctx: Context) -> Finding:
    report = image_updates.audit(ctx.repo, image_updates.tracked(ctx.repo))
    ctx.notices.extend(report.text.splitlines())
    return passing(report.text)
