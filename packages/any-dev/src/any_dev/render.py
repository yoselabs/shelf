"""What the verbs print: a small table for a session, the last lines of the log of whatever failed."""

from __future__ import annotations

import time
from typing import TYPE_CHECKING

from any_dev.layout import tail_lines
from any_dev.record import FAILED, STARTING, STOPPED

if TYPE_CHECKING:
    from any_dev.client import Status
    from any_dev.record import Row

LOG_LINES = 15


def render(status: Status, *, now: float | None = None) -> str:
    """The block ``up`` and ``status`` print; for a session that is not running, one line saying why."""
    record = status.record
    layout = status.layout
    if record is None or not status.live:
        return _ended(status)
    age = _age((time.time() if now is None else now) - record.started)
    width = max((len(row.name) for row in status.services), default=0)
    lines = [f"dev: {record.repo} @ {layout.root.name} ({'starting' if record.state == STARTING else 'up'} {age})"]
    lines.extend(_row(row, width) for row in status.services)
    lines.append("logs: .cache/dev/logs/   stop: python -m any_dev stop")
    return "\n".join(lines)


def failure_logs(status: Status) -> str:
    """The last lines of the log of each service that is down, or of the one a failed start names."""
    record = status.record
    if record is None:
        return ""
    names = {row.name for row in status.services if row.state in {"down", "terminal", "unresponsive"}}
    if record.state == FAILED and record.failed:
        names.add(record.failed)
    parts = []
    for name in sorted(names):
        lines = tail_lines(status.layout.log(name), LOG_LINES)
        parts.append(f"--- {name}: last {len(lines)} log lines ({status.layout.log(name)}) ---\n" + "\n".join(lines))
    return "\n".join(parts)


def _ended(status: Status) -> str:
    record = status.record
    if record is None:
        return "dev: not running"
    if record.state == FAILED:
        return f"dev: failed to start: {record.reason}"
    if record.state == STOPPED and record.reason:
        return f"dev: stopped ({record.reason})"
    return "dev: not running"


def _row(row: Row, width: int) -> str:
    shown = "ready" if row.state == "up" else row.state
    if row.state != "up" and row.reason:
        shown += f" ({row.reason})"
    mark = "   <- open this" if row.primary else ""
    return f"  {row.name:<{width}}  {row.url or '(no address yet)'}   {shown}{mark}"


def _age(seconds: float) -> str:
    if seconds < 60:
        return f"{seconds:.0f} s"
    if seconds < 3600:
        return f"{seconds / 60:.0f} min"
    return f"{seconds // 3600:.0f} h {seconds % 3600 // 60:.0f} min"
