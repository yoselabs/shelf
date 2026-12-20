"""One row per service across sessions: what ``status --all`` prints, as a small table or as JSON with stable keys."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from any_dev import client, index
from any_dev.record import STARTING
from any_dev.render import age_text, session_age

if TYPE_CHECKING:
    from collections.abc import Mapping

    from any_dev.client import Status

_HEADER = ("SESSION", "SERVICE", "STATE", "URL", "PID", "AGE", "WORKTREE")


@dataclass(frozen=True)
class Line:
    """One service of one live session. ``state`` is ``up``, ``down`` or ``starting``; ``age_s`` counts from the session's start."""

    session: str
    repo: str
    worktree: str
    service: str
    state: str
    url: str | None
    pid: int | None
    age_s: int
    primary: bool
    listens: bool


def session_name(status: Status) -> str:
    """``<repo>@<worktree folder>``, what every row shows and what ``--session`` matches by prefix."""
    record = status.record
    return f"{record.repo if record is not None else status.layout.repo.name}@{status.layout.root.name}"


def lines_of(status: Status, *, now: float | None = None) -> tuple[Line, ...]:
    """The rows of one live session; none for a session that is not running."""
    record = status.record
    if record is None or not status.live:
        return ()
    age = int(session_age(record, now=now))
    return tuple(
        Line(
            session=session_name(status),
            repo=record.repo,
            worktree=record.worktree,
            service=row.name,
            state=_state(record.state, row.state),
            url=row.url,
            pid=row.pid,
            age_s=age,
            primary=row.primary,
            listens=row.ready is not None,
        )
        for row in status.services
    )


def live_sessions(env: Mapping[str, str]) -> tuple[tuple[Status, ...], str | None]:
    """Every live session of this user, read through the index (dead pointers deleted), and the index's problem if it had one."""
    found = index.listing(env)
    sessions = tuple(seen for worktree in found.worktrees if (seen := client.observe(Path(worktree))).live and seen.record is not None)
    return sessions, found.problem


def render_table(lines: tuple[Line, ...]) -> str:
    """A table, no prose; ``no sessions`` when there are none."""
    if not lines:
        return "no sessions"
    rows = [
        (
            x.session,
            x.service,
            x.state,
            x.url or ("-" if x.listens else "no port"),
            str(x.pid) if x.pid else "-",
            age_text(x.age_s),
            x.worktree,
        )
        for x in lines
    ]
    widths = [max(len(cell) for cell in column) for column in zip(_HEADER, *rows, strict=True)]
    return "\n".join("  ".join(cell.ljust(width) for cell, width in zip(row, widths, strict=True)).rstrip() for row in (_HEADER, *rows))


def render_json(lines: tuple[Line, ...]) -> str:
    """A JSON list of objects with the keys of :class:`Line`, in that order."""
    return json.dumps([asdict(x) for x in lines], indent=1)


def _state(session_state: str, service_state: str) -> str:
    if service_state == "up":
        return "up"
    if session_state == STARTING or service_state in {"idle", "starting"}:
        return "starting"
    return "down"
