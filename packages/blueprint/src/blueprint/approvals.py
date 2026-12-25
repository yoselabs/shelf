"""`[[approval]]`: the owner's yes to one rule in one file, the record behind every exception no other shape carries.

    [[approval]]
    rule = "noqa:S608"            # or plugin-off:<plugin>, floor:<setting>, ignore:<CODE>
    file = "src/app/query.py"     # one path, never a pattern
    count = 1                     # silencers only: how many of this rule this file may hold
    reason = "the table name is a constant"
    decided_by = "owner"          # the owner's to write, on the day they said yes
    confirmed_on = 2026-12-25

An agent never writes `decided_by = "owner"` or `confirmed_on` for the owner. A record lacking the reason or the dated yes, or
naming a pattern, grants nothing and fails `layout.exceptions-confirmed`.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import UTC, date, datetime
from typing import TYPE_CHECKING

from blueprint import config
from blueprint.exemption import ExceptionRecord, Shape

if TYPE_CHECKING:
    from pathlib import Path

# What an agent is told when a yes is missing, the same words in every fix text.
ASK = (
    "ask the owner about each one; only the owner's yes records it, so an agent never writes "
    '`decided_by = "owner"` or `confirmed_on` for them: give them the record without those two lines'
)
_PATTERN = ("*", "?")


def local_today() -> date:
    """The calendar date where the owner is: the day `confirmed_on` is judged against."""
    return datetime.now(UTC).astimezone().date()


@dataclass(frozen=True)
class Approval:
    record: ExceptionRecord
    count: int

    @property
    def key(self) -> tuple[str, str]:
        return self.record.row, self.record.subject

    def problem(self, today: date) -> str | None:
        """Why the record grants nothing, or None."""
        rule, file = self.key
        if not rule or not file:
            return "needs both `rule` and `file`"
        if any(mark in rule + file for mark in _PATTERN) or file.endswith("/"):
            return "names a pattern or a folder; one record is one rule in one file"
        if not self.record.reason.strip():
            return "has no reason"
        return self.record.lacks_yes(today)


def load(repo: Path) -> tuple[Approval, ...]:
    """Every `[[approval]]` the repo records, valid or not."""
    return tuple(Approval(Shape.APPROVAL.parse(asdict(a)), a.count) for a in config.state(repo)[0].approvals)


def granted(repo: Path, today: date) -> dict[tuple[str, str], int]:
    """`(rule, file)` -> the count the owner approved, over the valid records only."""
    out: dict[tuple[str, str], int] = {}
    for approval in load(repo):
        if approval.problem(today) is None:
            out[approval.key] = out.get(approval.key, 0) + approval.count
    return out
