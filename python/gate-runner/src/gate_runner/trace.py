from __future__ import annotations

import json
import re
import statistics
import time
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

__all__ = ["MAX_BYTES", "Stat", "Step", "Trace", "Usual", "log_tail", "parse", "read", "stats", "usual"]

MAX_BYTES = 1024 * 1024
MAX_STEPS = 200
TEXT = 300
TAIL = 4096
_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")
_PASSED = {"pass", "ok"}
SLOW_RATIO = 2.0
SLOW_EXTRA = 5.0
MIN_RUNS = 3
KEEP = 20


@dataclass(frozen=True)
class Usual:
    """What a step usually takes: the median of its last passes, and how many passes stand behind it."""

    seconds: float
    runs: int


@dataclass(frozen=True)
class Stat:
    """One step over time: runs that ran it, mean and 90th percentile seconds, share that failed, and its last durations."""

    name: str
    runs: int
    mean: float
    p90: float
    fail_rate: float
    recent: tuple[float, ...]


@dataclass(frozen=True)
class Step:
    name: str
    state: str
    began: float | None
    ran: float | None
    ended: float | None
    seconds: float
    wait: float
    why: str
    log: str
    lane: int
    usual: Usual | None
    slow: bool


@dataclass(frozen=True)
class Trace:
    run: str
    state: str
    verdict: str
    label: str
    commit: str
    tree: str
    started: str
    seconds: float
    queue: dict[str, object] | None
    gate_wait: float
    steps: tuple[Step, ...]
    last: str

    @property
    def lanes(self) -> int:
        return 1 + max((step.lane for step in self.steps if step.ran is not None), default=-1)

    @property
    def held_up(self) -> tuple[str, ...]:
        return tuple(step.name for step in sorted(self.steps, key=lambda s: -s.wait) if step.wait >= SLOW_EXTRA)


def _text(value: object, cap: int = TEXT) -> str:
    return _CONTROL.sub("", value)[:cap] if isinstance(value, str) else ""


def _object(value: object) -> dict[str, object]:
    items: dict[object, object] = value if isinstance(value, dict) else {}
    return {key: item for key, item in items.items() if isinstance(key, str)}


def _number(value: object) -> float | None:
    return float(value) if isinstance(value, int | float) and not isinstance(value, bool) and value == value and abs(value) < 1e12 else None  # noqa: PLR0124


def usual(rows: Sequence[Mapping[str, object]], step: str) -> Usual | None:
    """Return the median of a step's last passes in `history.jsonl` rows; none while fewer than three passes exist."""
    secs = [s for row in rows if row.get("step") == step and row.get("status") == "pass" and (s := _number(row.get("seconds"))) is not None]
    secs = secs[-KEEP:]
    return Usual(statistics.median(secs), len(secs)) if len(secs) >= MIN_RUNS else None


def _lanes(spans: Sequence[tuple[float, float, str]]) -> dict[str, int]:
    free: list[float] = []
    lanes: dict[str, int] = {}
    for began, ended, name in sorted(spans):
        lane = next((i for i, busy in enumerate(free) if busy <= began), len(free))
        if lane == len(free):
            free.append(ended)
        else:
            free[lane] = ended
        lanes[name] = lane
    return lanes


def _state(info: Mapping[str, object], outcome: str) -> str:
    status = _text(info.get("status"))
    if status == "skipped":
        return "reused" if outcome == "reused" else "skipped"
    if status == "running":
        return "running" if _number(info.get("ran")) is not None or _number(info.get("began")) is None else "waiting"
    return {"pass": "pass", "FAIL": "fail", "fail": "fail", "stop": "stopped", "pending": "pending"}.get(status, "pending")


def _slow(state: str, seconds: float, found: Usual | None) -> bool:
    return (
        found is not None
        and state in {"running", "pass", "fail"}
        and seconds >= max(found.seconds * SLOW_RATIO, found.seconds + SLOW_EXTRA)
    )


def parse(text: str, rows: Sequence[Mapping[str, object]] = (), *, now: float | None = None) -> Trace | None:
    """Read a gate summary as untrusted data: bounded, typed, strings clamped. None when it is not one."""
    try:
        loaded = json.loads(text) if len(text) <= MAX_BYTES else None
    except ValueError:
        return None
    body = _object(loaded)
    raw = _object(body.get("steps")) if "steps" in body else None
    if raw is None:
        return None
    now = time.time() if now is None else now
    spans: list[tuple[float, float, str]] = []
    built: dict[str, tuple[Mapping[str, object], str]] = {}
    for name, value in list(raw.items())[:MAX_STEPS]:
        if isinstance(value, dict):
            info = _object(value)
            built[_text(name, 80)] = (info, _text(info.get("outcome"), 20))
    for name, (info, _) in built.items():
        if (ran := _number(info.get("ran"))) is not None:
            spans.append((ran, _number(info.get("ended")) or now, name))
    lanes = _lanes(spans)
    steps: list[Step] = []
    for name, (info, outcome) in built.items():
        state = _state(info, outcome)
        began, ran, ended = (_number(info.get(key)) for key in ("began", "ran", "ended"))
        seconds = (ended or now) - ran if ran is not None else _number(info.get("seconds")) or 0.0
        found = usual(rows, name)
        steps.append(
            Step(
                name,
                state,
                began,
                ran,
                ended,
                round(max(0.0, seconds), 1),
                _number(info.get("wait")) or 0.0,
                _text(info.get("why")),
                _text(info.get("log"), 500),
                lanes.get(name, 0),
                found,
                _slow(state, seconds, found),
            )
        )
    queue = _object(body["queue"]) if isinstance(body.get("queue"), dict) else None
    ended_steps = [s for s in steps if s.ended is not None]
    last = max(ended_steps, key=lambda s: s.ended or 0.0).name if ended_steps else ""
    return Trace(
        _text(body.get("run"), 80),
        _text(body.get("state"), 60),
        _text(body.get("verdict"), 20),
        _text(body.get("label"), 80),
        _text(body.get("commit"), 40),
        _text(body.get("tree"), 40),
        _text(body.get("started"), 40),
        _number(body.get("seconds")) or 0.0,
        _queue(queue),
        _number(body.get("gate_wait_seconds")) or 0.0,
        tuple(steps),
        last,
    )


def _queue(queue: Mapping[str, object] | None) -> dict[str, object] | None:
    if queue is None:
        return None
    held = _object(queue.get("holder"))
    since = _number(held.get("since"))
    return {
        "state": _text(queue.get("state"), 20),
        "for": _text(queue.get("for"), 40),
        "since": _number(queue.get("since")),
        "holder": {"who": _text(held.get("who")), "pid": _number(held.get("pid")), **({"since": since} if since is not None else {})},
    }


def read(folder: Path, rows: Sequence[Mapping[str, object]] = (), *, now: float | None = None) -> Trace | None:
    """`summary.json` in a gate's log folder, unless it is a link, missing or over the size cap."""
    path = folder / "summary.json"
    try:
        if path.is_symlink() or path.stat().st_size > MAX_BYTES:
            return None
        return parse(path.read_text(encoding="utf-8", errors="replace"), rows, now=now)  # lossy-ok: display
    except OSError:
        return None


def log_tail(folder: Path, step: Step, cap: int = TAIL) -> str:
    """Return the end of a step's log, only when the file sits inside the gate's folder and is no link; read at most `cap` bytes."""
    name = Path(step.log).name
    path = folder / name
    try:
        if not name or path.is_symlink() or not path.resolve().is_relative_to(folder.resolve()):
            return ""
        with path.open("rb") as handle:
            handle.seek(0, 2)
            handle.seek(max(0, handle.tell() - cap))
            return _CONTROL.sub("", handle.read().decode("utf-8", errors="replace"))  # lossy-ok: display
    except OSError:
        return ""


def stats(rows: Sequence[Mapping[str, object]], *, last: int = 10) -> list[Stat]:
    """Return per-step figures from `history.jsonl` rows, slowest mean first; skipped and stopped rows do not count."""
    ran: dict[str, list[tuple[float, bool]]] = {}
    for row in rows:
        name, status, secs = row.get("step"), row.get("status"), _number(row.get("seconds"))
        if isinstance(name, str) and name != "<run>" and status in {"pass", "FAIL", "fail"} and secs is not None:
            ran.setdefault(name, []).append((secs, status != "pass"))
    found = [
        Stat(
            name,
            len(runs),
            round(statistics.fmean(s for s, _ in runs), 1),
            sorted(s for s, _ in runs)[min(len(runs) - 1, int(len(runs) * 0.9))],
            round(sum(failed for _, failed in runs) / len(runs), 2),
            tuple(s for s, _ in runs[-last:]),
        )
        for name, runs in ran.items()
    ]
    return sorted(found, key=lambda stat: -stat.mean)
