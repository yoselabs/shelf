"""bd's JSON as frozen records. Reads tolerate omitted fields and extra keys; a row without an id is malformed."""

from __future__ import annotations

import enum
from dataclasses import dataclass, field
from datetime import datetime
from typing import TYPE_CHECKING

from beads_client.errors import malformed

if TYPE_CHECKING:
    from collections.abc import Mapping


class BeadStatus(enum.StrEnum):
    """The stored statuses bd names (``bd list --status``); members are the wire strings, so they compare with ``Bead.status``."""

    OPEN = "open"
    IN_PROGRESS = "in_progress"
    BLOCKED = "blocked"
    DEFERRED = "deferred"
    CLOSED = "closed"


#: bd's dependency type for "cannot start until the other closes" (``bd dep add --type``; its default).
DEP_BLOCKS = "blocks"


@dataclass(frozen=True)
class Dep:
    id: str
    type: str = ""
    title: str = ""
    status: str = ""
    close_reason: str = ""


@dataclass(frozen=True)
class Comment:
    author: str
    text: str
    created_at: str = ""


@dataclass(frozen=True)
class Bead:
    id: str
    title: str = ""
    status: str = ""
    issue_type: str = ""
    priority: int | None = None
    assignee: str = ""
    labels: tuple[str, ...] = ()
    parent: str = ""
    description: str = ""
    design: str = ""
    acceptance_criteria: str = ""
    notes: str = ""
    dependencies: tuple[Dep, ...] = ()
    metadata: dict[str, object] = field(default_factory=dict)
    lease_expires_at: str = ""
    close_reason: str = ""
    created_at: str = ""
    closed_at: str = ""
    updated_at: str = ""
    external_ref: str = ""  # the key a tracker outside bd holds this bead under (`bd create --external-ref`); "" when none
    comment_count: int = 0

    def lease_expired(self, now: float) -> bool:
        """The lease ran out at or before ``now`` (epoch seconds); False when bd recorded none. An unreadable one raises ValueError."""
        return bool(self.lease_expires_at) and datetime.fromisoformat(self.lease_expires_at).timestamp() <= now


@dataclass(frozen=True)
class Revision:
    """One state of a bead as bd's history recorded it: the text, acceptance criteria and status after a commit of the database."""

    at: str
    title: str
    description: str
    status: str
    acceptance_criteria: str = ""


@dataclass(frozen=True)
class NewBead:
    title: str
    issue_type: str = "task"
    priority: int | None = None
    description: str = ""
    acceptance_criteria: str = ""
    labels: tuple[str, ...] = ()
    parent: str = ""
    deps: tuple[str, ...] = ()
    no_inherit_labels: bool = False
    external_ref: str = ""
    id: str = ""


def _str(d: Mapping[str, object], key: str) -> str:
    v = d.get(key)
    return v if isinstance(v, str) else ""


def _text(d: Mapping[str, object], key: str) -> str:
    value = d.get(key, "")
    if not isinstance(value, str):
        msg = f"present {key!r} must be text, got {type(value).__name__}"
        raise malformed(msg)
    return value


def _dependency_value(d: Mapping[str, object], keys: tuple[str, str]) -> str:
    values = [_text(d, key) for key in keys if key in d]
    if not values or any(not value.strip() for value in values):
        msg = f"dependency requires a nonempty {' or '.join(keys)}"
        raise malformed(msg)
    return values[0]


def _dependencies(d: Mapping[str, object]) -> tuple[Dep, ...]:
    if "dependencies" not in d:
        return ()
    rows = d["dependencies"]
    if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
        msg = "present dependencies must be an array of dependency records"
        raise malformed(msg)
    return tuple(dep_of(row) for row in rows)


def dep_of(d: Mapping[str, object]) -> Dep:
    # `list` prints depends_on_id/type, `show` prints id/dependency_type
    return Dep(
        id=_dependency_value(d, ("id", "depends_on_id")),
        type=_dependency_value(d, ("dependency_type", "type")),
        title=_text(d, "title"),
        status=_text(d, "status"),
        close_reason=_text(d, "close_reason"),
    )


def bead_of(d: Mapping[str, object]) -> Bead:
    prio, labels, meta = d.get("priority"), d.get("labels"), d.get("metadata")
    return Bead(
        id=str(d["id"]),
        title=_text(d, "title"),
        status=_str(d, "status"),
        issue_type=_str(d, "issue_type"),
        priority=prio if isinstance(prio, int) else None,
        assignee=_str(d, "assignee"),
        labels=tuple(sorted(x for x in labels if isinstance(x, str))) if isinstance(labels, list) else (),
        parent=_str(d, "parent"),
        description=_text(d, "description"),
        design=_str(d, "design"),
        acceptance_criteria=_text(d, "acceptance_criteria"),
        notes=_str(d, "notes"),
        dependencies=_dependencies(d),
        metadata=dict(meta) if isinstance(meta, dict) else {},
        lease_expires_at=_str(d, "lease_expires_at"),
        close_reason=_str(d, "close_reason"),
        created_at=_str(d, "created_at"),
        closed_at=_str(d, "closed_at"),
        updated_at=_str(d, "updated_at"),
        external_ref=_str(d, "external_ref"),
        comment_count=count if isinstance(count := d.get("comment_count"), int) and not isinstance(count, bool) else 0,
    )


def beads_of(data: object, raw: str = "") -> list[Bead]:
    """A complete bead read: one malformed row faults the whole response."""
    rows = data if isinstance(data, list) else [data] if isinstance(data, dict) and "id" in data else None
    if rows is None or any(not isinstance(r, dict) or not isinstance(r.get("id"), str) or not r["id"] for r in rows):
        raise malformed(raw.strip()[:500])
    return [bead_of(r) for r in rows]


def _shown(r: Revision) -> tuple[str, str, str, str]:
    return (r.title, r.description, r.status, r.acceptance_criteria)


def revisions_of(data: object, raw: str = "") -> list[Revision]:
    """bd's history rows, newest first, as the states a bead went through, oldest first; a commit that left the text and status as
    they were adds nothing (bd prints one row per commit of the database, whether the bead changed or not)."""
    if not isinstance(data, list) or any(not isinstance(r, dict) or not isinstance(r.get("Issue"), dict) for r in data):
        raise malformed(raw.strip()[:500])
    states: list[Revision] = []
    for row in reversed(data):
        issue = row["Issue"]
        state = Revision(
            _str(row, "CommitDate"),
            _text(issue, "title"),
            _text(issue, "description"),
            _str(issue, "status"),
            _text(issue, "acceptance_criteria"),
        )
        if not states or _shown(states[-1]) != _shown(state):
            states.append(state)
    return states


def comments_of(data: object, raw: str = "") -> list[Comment]:
    if not isinstance(data, list) or any(not isinstance(r, dict) for r in data):
        raise malformed(raw.strip()[:500])
    return [Comment(author=_str(r, "author"), text=_str(r, "text"), created_at=_str(r, "created_at")) for r in data]
