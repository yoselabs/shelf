"""``Bd.close_owned``: close a bead the caller holds, answering what happened instead of raising for the ordinary refusals."""

from __future__ import annotations

import enum
from dataclasses import dataclass
from typing import TYPE_CHECKING

from beads_client.errors import BdError

if TYPE_CHECKING:
    from beads_client.client import Bd


class CloseOutcome(enum.StrEnum):
    CLOSED = "closed"
    ALREADY_CLOSED = "already_closed"
    CLAIM_LOST = "claim_lost"  # another or no assignee, or bd's fence refused
    BLOCKED = "blocked"  # bd refuses the close itself: open children or blockers
    MISSING = "missing"  # no such bead


@dataclass(frozen=True)
class CloseResult:
    """``assignee``: the holder as read for ``claim_lost`` (None when bd's fence refused and the holder was not read);
    ``detail``: bd's own words for ``blocked``."""

    outcome: CloseOutcome
    assignee: str | None = None
    detail: str = ""


def close_owned(bd: Bd, bead: str, reason: str, if_assignee: str) -> CloseResult:
    """One read, then ``Bd.close`` fenced to ``if_assignee`` (bd refuses a close by a non-assignee, and closing a closed bead as its
    assignee changes nothing: measured on 1.3.1). Closed already -> ALREADY_CLOSED, never closed twice. Any other failure raises."""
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
