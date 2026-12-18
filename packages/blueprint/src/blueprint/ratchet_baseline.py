"""A ratchet used as an adoption baseline is an exception, not a default (ADR 0042, shelf-nbmm.134).

A `[[ratchet]]` is strict: a number that only shrinks, from the first run. Freezing today's count of an unfixed backlog is the
exception, so the entry says so with `baseline = true` and carries what every exception carries: `until` (the day it stops
excusing) and the owner's yes, `decided_by = "owner"` and `confirmed_on = <the day they said it>`. An agent never writes the
owner's fields for them. `gate.ratchets` fails a baseline missing any of these or past its `until`; a plain ratchet is untouched.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from datetime import date

    from blueprint.config import RatchetEntry

FIX = (
    'a baseline is an exception: ask the owner; on their yes record `decided_by = "owner"`, `confirmed_on = <the day they said it>` and '
    "`until = <the day to be clean by>`, or fix the backlog and drop `baseline = true`. An agent never writes the owner's fields (ADR 0042)"
)


def _lacking(entry: RatchetEntry, today: date) -> list[str]:
    lacks: list[str] = []
    if entry.until is None:
        lacks.append("no `until` date (YYYY-MM-DD, unquoted)")
    elif entry.until < today:
        lacks.append(f"expired {entry.until.isoformat()}")
    if entry.decided_by != "owner":
        lacks.append('decided_by is not "owner"')
    if entry.confirmed_on is None:
        lacks.append("no confirmed_on date")
    elif entry.confirmed_on > today:
        lacks.append(f"confirmed_on {entry.confirmed_on.isoformat()} is in the future")
    return lacks


def gaps(entries: tuple[RatchetEntry, ...], today: date) -> list[str]:
    """One line per adoption baseline that lacks `until`, the owner's yes, or has expired; empty when each is whole."""
    return [f"ratchet `{e.name}` is a baseline with {'; '.join(lacks)}" for e in entries if e.baseline and (lacks := _lacking(e, today))]
