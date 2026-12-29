from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from blueprint.config_table import Table


@dataclass(frozen=True)
class WaiverEntry:
    id: str
    reason: str
    since: object
    until: object
    project: str
    decided_by: str = ""
    confirmed_on: object = None
    said: str = ""
    approved_claim: str = ""


def read(table: Table) -> tuple[WaiverEntry, ...]:
    return tuple(
        WaiverEntry(
            w.text("id"),
            w.text("reason"),
            w.raw("since"),
            w.raw("until"),
            w.text("project"),
            w.text("decided_by"),
            w.raw("confirmed_on"),
            w.text("said"),
            w.text("approved_claim"),
        )
        for w in table.tables("waivers")
    )
