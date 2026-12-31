from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from blueprint import image_registry, image_updates
from blueprint.model import check, failing, passing

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    from blueprint.model import Context, Finding

RESOLVER = "image-resolver"


@dataclass(frozen=True)
class DigestSource:
    resolve: Callable[[str], str]


@check(
    "stack.images-current",
    "the audit lists image pins behind their registry; updates require the owner's yes",
    audit_only=True,
    layer="stack",
    applies=lambda p: bool({"dockerfile", "compose"} & set(p.stacks)),
    applies_when="the repository has Dockerfiles or Compose files",
)
def current(ctx: Context) -> Finding:
    given = ctx.memo.get(RESOLVER)
    return audit_current(ctx, given.resolve if isinstance(given, DigestSource) else image_registry.resolve, image_updates.tracked)


def audit_current(
    ctx: Context, resolver: Callable[[str], str] = image_registry.resolve, paths: Callable[[Path], list[str]] = image_updates.tracked
) -> Finding:
    report = image_updates.audit(ctx.repo, paths(ctx.repo), resolver)
    ctx.notices.extend(report.text.splitlines())
    if report.updates:
        return failing(report.text, "ask the owner, then run the `blueprint image-update --approve` command each line prints")
    return passing(report.text)
