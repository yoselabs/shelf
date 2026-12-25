from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import UTC, date, datetime
from typing import TYPE_CHECKING

from blueprint import config
from blueprint.exemption import ExceptionRecord, Shape

if TYPE_CHECKING:
    from pathlib import Path

ASK = (
    "ask the owner about each one; only the owner's yes records it, so an agent never writes "
    '`decided_by = "owner"` or `confirmed_on` for them: give them the record without those two lines'
)
_PATTERN = ("*", "?")


def local_today() -> date:
    return datetime.now(UTC).astimezone().date()


@dataclass(frozen=True)
class Approval:
    record: ExceptionRecord
    count: int

    @property
    def key(self) -> tuple[str, str]:
        return self.record.row, self.record.subject

    def problem(self, today: date) -> str | None:
        rule, file = self.key
        if not rule or not file:
            return "needs both `rule` and `file`"
        if any(mark in rule + file for mark in _PATTERN) or file.endswith("/"):
            return "names a pattern or a folder; one record is one rule in one file"
        if not self.record.reason.strip():
            return "has no reason"
        return self.record.lacks_yes(today)


def load(repo: Path) -> tuple[Approval, ...]:
    return tuple(Approval(Shape.APPROVAL.parse(asdict(a)), a.count) for a in config.state(repo)[0].approvals)


def granted(repo: Path, today: date) -> dict[tuple[str, str], int]:
    out: dict[tuple[str, str], int] = {}
    for approval in load(repo):
        if approval.problem(today) is None:
            out[approval.key] = out.get(approval.key, 0) + approval.count
    return out
