from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import TYPE_CHECKING

from blueprint import approvals, config
from blueprint.exemption import Kind, Shape

if TYPE_CHECKING:
    from datetime import date
    from pathlib import Path

    from blueprint.model_types import Override
    from blueprint.profile import State
    from blueprint.tally import Run
    from blueprint.waivers import Waiver

KINDS_THAT_ARE_EXCEPTIONS = ("override", "waiver")
_DEAD_MARKERS = (" is dead", " is unused", " excuses nothing", " names no checkpoint", " is not a checkpoint")


@dataclass(frozen=True)
class Entry:
    kind: str
    id: str
    scope: str
    decided_by: str
    until: date | None
    live: bool
    why: str = ""


def _notice_for(run: Run, kind: str, entry_id: str, scope: str) -> str:
    head = f"{kind} `{entry_id}`"
    for notice in run.notices:
        if not notice.startswith(head) or not any(m in notice for m in _DEAD_MARKERS):
            continue
        if scope and " scope `" in notice and f"scope `{scope}`" not in notice:
            continue
        return notice.removeprefix(head).strip()
    return ""


def _override(o: Override, run: Run, today: date) -> Entry:
    why = o.problem(today) or _notice_for(run, "override", o.id, o.scope)
    return Entry("fact" if o.record.kind is Kind.FACT else "override", o.id, o.scope, o.decided_by, o.expires, not why, why)


def _waiver(w: Waiver, run: Run) -> Entry:
    why = w.problem or _notice_for(run, "waiver", w.id, "")
    return Entry("waiver", w.id, w.project, w.decided_by or "unknown", w.until, not why, why)


def build(repo: Path, state: State, run: Run, today: date) -> tuple[Entry, ...]:
    overrides = [_override(o, run, today) for o in state.overrides]
    waivers = [_waiver(w, run) for w in state.waivers if w.id]
    records = [Shape.BASELINE.parse(asdict(r)) for r in config.state(repo)[0].ratchets if r.baseline]
    baselines = [Entry("baseline", r.subject, "", r.decided_by or "agent", r.until, live=True) for r in records]
    approved = [
        Entry("approval", a.record.row, a.record.subject, a.record.decided_by or "unknown", None, not why, why)
        for a in approvals.load(repo)
        for why in [a.problem(today) or ""]
    ]
    return (*overrides, *waivers, *baselines, *approved)


def count(entries: tuple[Entry, ...] | list[Entry]) -> int:
    return sum(e.live and e.kind in KINDS_THAT_ARE_EXCEPTIONS for e in entries)


def lines(entries: tuple[Entry, ...]) -> list[str]:
    out = []
    for e in entries:
        scope = f" ({e.scope})" if e.scope else ""
        until = e.until.isoformat() if e.until else "no end"
        state = "live" if e.live else f"dead: {e.why}"
        out.append(f"{e.kind} `{e.id}`{scope} | decided by {e.decided_by} | until {until} | {state}")
    return out
