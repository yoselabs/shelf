"""One `[[approval]]` of the state file, as written; `blueprint.approvals` judges it."""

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


def read(state: Table) -> tuple[ApprovalEntry, ...]:
    """Every `[[approval]]` of the parsed state file."""
    return tuple(
        ApprovalEntry(a.text("rule"), a.text("file"), a.count("count") or 0, a.text("reason"), a.text("decided_by"), a.raw("confirmed_on"))
        for a in state.tables("approval")
    )
