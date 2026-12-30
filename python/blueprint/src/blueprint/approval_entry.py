from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from blueprint.config_table import Table


@dataclass(frozen=True)
class ApprovalEntry:
    rule: str
    file: str
    count: int
    reason: str
    decided_by: str
    confirmed_on: object = None
    said: str = ""
    approved_claim: str = ""
    until: object = None


def read(state: Table) -> tuple[ApprovalEntry, ...]:
    return tuple(
        ApprovalEntry(
            a.text("rule"),
            a.text("file"),
            a.count("count") or 0,
            a.text("reason"),
            a.text("decided_by"),
            a.raw("confirmed_on"),
            a.text("said"),
            a.text("approved_claim"),
            a.raw("until"),
        )
        for a in state.tables("approval")
    )
