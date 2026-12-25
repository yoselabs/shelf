"""`ExceptionRecord`: the one parser and writer for what a repo records an exception or a declared fact in (ADR 0042).

Shapes read here: `[[override]]`, `[[tool.blueprint.waivers]]`, the old `[[profile.ignore]]`, the allow files (`.config/stdlib-shadow/`,
`.config/dep-audit/`, `.config/hidden-files/`: a bare reason or a table), `[[shared]]`, a `[[ratchet]]` baseline and `[[approval]]`
(one rule in one file). Not yet: `image-pin-exempt`, a bare value with no reason or owner fields.

A record's kind: `disagreement` (an override or a waiver: the owner's, always), `debt` (a ratchet baseline, or a dated allow entry) or
`fact` (the rest: a `detection` override, an ignore, a shared folder, a permanent allow entry). Only a disagreement needs
`decided_by = "owner"` and `confirmed_on`, and the writer never writes either.

Every shape reads a date the same way (a TOML date, a datetime as its day, an ISO string) and strips every text field but `reason`.
What stays per shape, because consumer files rely on it: the date key (`expires` for an override and an ignore, else `until`), the
default of a missing `decided_by`, and what a shape requires (the caller judges that and words the problem).

Stdlib only: the rendered `stdlib-shadow` and `dep-audit` steps run as `python -I -m blueprint.<name>`.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date, datetime
from enum import StrEnum
from typing import cast

# The row id of an override that skips a path in detection and role globs: a declared fact, not an exception.
DETECTION = "detection"


class Shape(StrEnum):
    """Where a record was written."""

    OVERRIDE = "override"
    WAIVER = "waiver"
    IGNORE = "ignore"
    ALLOW = "allow"
    SHARED = "shared"
    BASELINE = "baseline"
    APPROVAL = "approval"

    def parse(self, entry: object, *, subject: str = "", row: str = "") -> ExceptionRecord:
        """The record of one entry: a table, or an allow file's bare reason. `subject` and `row` name what the entry itself does not."""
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
    """What a record says (ADR 0042)."""

    FACT = "fact"
    DEBT = "debt"
    DISAGREEMENT = "disagreement"


@dataclass(frozen=True)
class _Keys:
    row: str = ""  # the entry key naming the row; empty when the shape names none
    subject: str = ""  # the entry key naming what is excused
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
    """One recorded exception or fact: the row it concerns, what it excuses, why, until when and whose decision."""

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
        """`ran out on <date>` when `today` is past `until`, else None."""
        return f"ran out on {self.until}" if self.until is not None and today > self.until else None

    def unconfirmed(self, today: date) -> str | None:
        """What a disagreement lacks of the owner's yes, or None; a fact and a debt need none."""
        return self.lacks_yes(today) if self.kind is Kind.DISAGREEMENT else None

    def lacks_yes(self, today: date) -> str | None:
        """What the record lacks of the owner's dated yes, whatever its kind; None when it has it."""
        if self.decided_by != "owner":
            return 'decided_by is not "owner"'
        if self.confirmed_on is None:
            return "no confirmed_on date"
        if self.confirmed_on > today:
            return f"confirmed_on {self.confirmed_on.isoformat()} is in the future"
        return None

    def toml(self) -> str:
        """The table an agent pastes into blueprint.toml: an override or a waiver, never with the owner's yes (ADR 0042)."""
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
    """A TOML date, a datetime (its day) or an ISO string; anything else is None."""
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str) and _is_iso(value.strip()):
        return date.fromisoformat(value.strip())
    return None
