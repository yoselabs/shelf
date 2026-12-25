from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date, datetime
from enum import StrEnum
from typing import cast

DETECTION = "detection"


class Shape(StrEnum):
    OVERRIDE = "override"
    WAIVER = "waiver"
    IGNORE = "ignore"
    ALLOW = "allow"
    SHARED = "shared"
    BASELINE = "baseline"
    APPROVAL = "approval"

    def parse(self, entry: object, *, subject: str = "", row: str = "") -> ExceptionRecord:
        table = cast("dict[str, object]", entry) if isinstance(entry, dict) else {"reason": entry}
        keys = _KEYS[self]

        def text(key: str) -> str:
            value = table.get(key)
            return value.strip() if isinstance(value, str) else ""

        reason = table.get("reason")
        return ExceptionRecord(
            self,
            row=text(keys.row) if keys.row else keys.fixed_row or row,
            subject=text(keys.subject) if keys.subject else subject,
            reason=reason if isinstance(reason, str) else "",
            until=day(table.get(keys.until)),
            since=day(table.get("since")),
            decided_by=text("decided_by"),
            confirmed_on=day(table.get("confirmed_on")),
            adr=text("adr"),
            project=text("project"),
        )


class Kind(StrEnum):
    FACT = "fact"
    DEBT = "debt"
    DISAGREEMENT = "disagreement"


@dataclass(frozen=True)
class _Keys:
    row: str = ""
    subject: str = ""
    until: str = "until"
    fixed_row: str = ""


_KEYS = {
    Shape.OVERRIDE: _Keys(row="id", subject="scope", until="expires"),
    Shape.WAIVER: _Keys(row="id"),
    Shape.IGNORE: _Keys(subject="path", until="expires", fixed_row=DETECTION),
    Shape.ALLOW: _Keys(),
    Shape.SHARED: _Keys(subject="path"),
    Shape.BASELINE: _Keys(subject="name"),
    Shape.APPROVAL: _Keys(row="rule", subject="file"),
}


@dataclass(frozen=True)
class ExceptionRecord:
    shape: Shape
    row: str = ""
    subject: str = ""
    reason: str = ""
    until: date | None = None
    since: date | None = None
    decided_by: str = ""
    confirmed_on: date | None = None
    adr: str = ""
    project: str = ""

    @property
    def kind(self) -> Kind:
        if self.shape in {Shape.WAIVER, Shape.APPROVAL} or (self.shape is Shape.OVERRIDE and self.row != DETECTION):
            return Kind.DISAGREEMENT
        if self.shape is Shape.BASELINE or (self.shape is Shape.ALLOW and self.until is not None):
            return Kind.DEBT
        return Kind.FACT

    def lapsed(self, today: date) -> str | None:
        return f"ran out on {self.until}" if self.until is not None and today > self.until else None

    def unconfirmed(self, today: date) -> str | None:
        return self.lacks_yes(today) if self.kind is Kind.DISAGREEMENT else None

    def lacks_yes(self, today: date) -> str | None:
        if self.decided_by != "owner":
            return 'decided_by is not "owner"'
        if self.confirmed_on is None:
            return "no confirmed_on date"
        if self.confirmed_on > today:
            return f"confirmed_on {self.confirmed_on.isoformat()} is in the future"
        return None

    def toml(self) -> str:
        if self.decided_by == "owner" or self.confirmed_on is not None:
            refused = 'an agent never writes decided_by = "owner" or confirmed_on: the owner\'s yes is theirs to record (ADR 0042)'
            raise ValueError(refused)
        if self.shape is Shape.OVERRIDE:
            lines = ["[[override]]", f"id = {json.dumps(self.row)}"]
            if self.subject:
                lines.append(f"scope = {json.dumps(self.subject)}")
            lines += [f"reason = {json.dumps(self.reason)}", f"decided_by = {json.dumps(self.decided_by or 'agent')}"]
            lines.append(f"expires = {self.until.isoformat()}" if self.until is not None else f"adr = {json.dumps(self.adr)}")
        elif self.shape is Shape.WAIVER:
            lines = ["[[tool.blueprint.waivers]]", f"id = {json.dumps(self.row)}", f"reason = {json.dumps(self.reason)}"]
            lines += [f'{key} = "{value.isoformat()}"' for key, value in (("since", self.since), ("until", self.until)) if value]
        else:
            unwritten = f"nothing writes a `{self.shape}` record"
            raise ValueError(unwritten)
        if self.project:
            lines.append(f"project = {json.dumps(self.project)}")
        return "\n".join(lines)


def _is_iso(text: str) -> bool:
    try:
        date.fromisoformat(text)
    except ValueError:
        return False
    return True


def day(value: object) -> date | None:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str) and _is_iso(value.strip()):
        return date.fromisoformat(value.strip())
    return None
