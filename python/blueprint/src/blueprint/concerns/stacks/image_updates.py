from __future__ import annotations

from typing import TYPE_CHECKING

from blueprint import image_registry, image_updates
from blueprint.model import check, passing

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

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
    return audit_current(ctx, image_registry.resolve, image_updates.tracked)


def audit_current(
    ctx: Context, resolver: Callable[[str], str] = image_registry.resolve, paths: Callable[[Path], list[str]] = image_updates.tracked
) -> Finding:
    report = image_updates.audit(ctx.repo, paths(ctx.repo), resolver)
    ctx.notices.extend(report.text.splitlines())
    return passing(report.text)
