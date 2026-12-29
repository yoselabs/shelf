from __future__ import annotations

from typing import TYPE_CHECKING

from blueprint.concerns.stacks.stack import PROVISIONAL_NOTE, provisional_finding
from blueprint.model import Finding, failing, passing

if TYPE_CHECKING:
    from blueprint.concerns.dev.surfaces import Hit
    from blueprint.model import Context

_SHOWN = 6
_WIDTH = 80
STATUS = "provisional"


def unexcused(ctx: Context, row_id: str, hits: list[Hit]) -> list[Hit]:
    return [hit for hit in hits if ctx.excused(row_id, hit.path, hit.line) is None]


def named(hits: list[Hit]) -> str:
    shown = [f"{hit.at()} (`{hit.text.strip()[:_WIDTH]}`)" for hit in hits[:_SHOWN]]
    more = f"; and {len(hits) - _SHOWN} more" if len(hits) > _SHOWN else ""
    return "; ".join(shown) + more


def judged(hits: list[Hit], *, ok: str, problem: str, fix: str) -> Finding:
    if not hits:
        return passing(ok + PROVISIONAL_NOTE)
    return provisional_finding(STATUS, failing(f"{problem}: {named(hits)}", fix))
