from __future__ import annotations

import enum
from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol

from beads_client.errors import BdError

if TYPE_CHECKING:
    from beads_client.records import Bead


class CloseOutcome(enum.StrEnum):
    CLOSED = "closed"
    ALREADY_CLOSED = "already_closed"
    CLAIM_LOST = "claim_lost"
    BLOCKED = "blocked"
    MISSING = "missing"


@dataclass(frozen=True)
class CloseResult:
    outcome: CloseOutcome
    assignee: str | None = None
    detail: str = ""


class Closer(Protocol):
    def show(self, bead: str) -> Bead | None: ...
    def close(self, bead: str, reason: str, *, if_assignee: str | None = None) -> None: ...


def close_owned(bd: Closer, bead: str, reason: str, if_assignee: str) -> CloseResult:
    found = bd.show(bead)
    if found is None:
        return CloseResult(CloseOutcome.MISSING)
    if found.status == "closed":
        return CloseResult(CloseOutcome.ALREADY_CLOSED)
    if found.assignee != if_assignee:
        return CloseResult(CloseOutcome.CLAIM_LOST, found.assignee)
    try:
        bd.close(bead, reason, if_assignee=if_assignee)
    except BdError as error:
        return _refused(error)
    return CloseResult(CloseOutcome.CLOSED)


def _refused(error: BdError) -> CloseResult:
    if error.kind in ("precondition", "not_claimable"):
        return CloseResult(CloseOutcome.CLAIM_LOST)
    if error.kind == "not_found":
        return CloseResult(CloseOutcome.MISSING)
    if error.kind == "close_refused":
        return CloseResult(CloseOutcome.BLOCKED, detail=error.text)
    raise error
