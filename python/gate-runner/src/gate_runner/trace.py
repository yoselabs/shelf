from __future__ import annotations

import json
import math
import os
import re
import stat
import statistics
import time
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from gate_runner.redact import redact

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

__all__ = ["MAX_BYTES", "Stat", "Step", "Trace", "Unreadable", "Usual", "log_tail", "parse", "read", "stats", "usual"]

MAX_BYTES = 1024 * 1024
MAX_STEPS = 200
TEXT = 300
TAIL = 4096
_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f\u200b-\u200f\u202a-\u202e\u2066-\u2069\ufeff]")
_PASSED = {"pass", "ok"}
SLOW_RATIO = 2.0
SLOW_EXTRA = 5.0
MIN_RUNS = 3
KEEP = 20
LIMIT = 1e12


@dataclass(frozen=True)
class Unreadable:
    reason: str


@dataclass(frozen=True)
class Usual:
    seconds: float
    runs: int


@dataclass(frozen=True)
class Stat:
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


def _finite(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    return float(value) if math.isfinite(value) and abs(value) < LIMIT else None


def usual(rows: Sequence[Mapping[str, object]], step: str) -> Usual | None:
    secs = [s for row in rows if row.get("step") == step and row.get("status") == "pass" and (s := _finite(row.get("seconds"))) is not None]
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
        return "running" if _finite(info.get("ran")) is not None or _finite(info.get("began")) is None else "waiting"
    return {"pass": "pass", "FAIL": "fail", "fail": "fail", "stop": "stopped", "pending": "pending"}.get(status, "pending")


def _ended_or(info: Mapping[str, object], now: float) -> float:
    ended = _finite(info.get("ended"))
    return now if ended is None else ended


def _slow(state: str, seconds: float, found: Usual | None) -> bool:
    return (
        found is not None
        and state in {"running", "pass", "fail"}
        and seconds >= max(found.seconds * SLOW_RATIO, found.seconds + SLOW_EXTRA)
    )


def _step(name: str, entry: tuple[Mapping[str, object], str], lane: int, now: float, rows: Sequence[Mapping[str, object]]) -> Step:
    info, outcome = entry
    state = _state(info, outcome)
    began, ran, ended = (_finite(info.get(key)) for key in ("began", "ran", "ended"))
    seconds = (now if ended is None else ended) - ran if ran is not None else _finite(info.get("seconds")) or 0.0
    found = usual(rows, name)
    wait, why, log = _finite(info.get("wait")) or 0.0, _text(info.get("why")), _text(info.get("log"), 500)
    return Step(name, state, began, ran, ended, round(max(0.0, seconds), 1), wait, why, log, lane, found, _slow(state, seconds, found))


def parse(text: str, rows: Sequence[Mapping[str, object]] = (), *, now: float | None = None) -> Trace | Unreadable:
    try:
        loaded = json.loads(text) if len(text) <= MAX_BYTES else None
    except (ValueError, RecursionError) as error:
        return Unreadable(f"not a JSON summary: {type(error).__name__}")
    body = _object(loaded)
    raw = _object(body.get("steps")) if "steps" in body else None
    if raw is None:
        return Unreadable("no steps")
    now = time.time() if now is None else now
    spans: list[tuple[float, float, str]] = []
    built: dict[str, tuple[Mapping[str, object], str]] = {}
    for name, value in list(raw.items())[:MAX_STEPS]:
        if isinstance(value, dict):
            info = _object(value)
            built.setdefault(_text(name, 80), (info, _text(info.get("outcome"), 20)))
    for name, (info, _) in built.items():
        if (ran := _finite(info.get("ran"))) is not None:
            spans.append((ran, _ended_or(info, now), name))
    lanes = _lanes(spans)
    steps = [_step(name, entry, lanes.get(name, 0), now, rows) for name, entry in built.items()]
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
        _finite(body.get("seconds")) or 0.0,
        _queue(queue),
        _finite(body.get("gate_wait_seconds")) or 0.0,
        tuple(steps),
        last,
    )


def _queue(queue: Mapping[str, object] | None) -> dict[str, object] | None:
    if queue is None:
        return None
    held = _object(queue.get("holder"))
    since = _finite(held.get("since"))
    return {
        "state": _text(queue.get("state"), 20),
        "for": _text(queue.get("for"), 40),
        "since": _finite(queue.get("since")),
        "holder": {"who": _text(held.get("who")), "pid": _finite(held.get("pid")), **({"since": since} if since is not None else {})},
    }


def _open(folder: Path, *names: str) -> int | Unreadable:
    if not names or any(name in {"", ".", ".."} or "/" in name for name in names):
        return Unreadable("not a plain file name")
    flags = os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW | os.O_CLOEXEC
    parent: int | None = None
    try:
        parent = os.open(folder, flags | os.O_DIRECTORY)
        for name in names[:-1]:
            child = os.open(name, flags | os.O_DIRECTORY, dir_fd=parent)
            os.close(parent)
            parent = child
        fd = os.open(names[-1], flags, dir_fd=parent)
    except OSError as error:
        return Unreadable(f"cannot open without following links: {error.strerror}")
    finally:
        if parent is not None:
            os.close(parent)
    if stat.S_ISREG(os.fstat(fd).st_mode):
        return fd
    os.close(fd)
    return Unreadable("not a regular file")


def read(folder: Path, rows: Sequence[Mapping[str, object]] = (), *, now: float | None = None) -> Trace | Unreadable:
    fd = _open(folder, "summary.json")
    if isinstance(fd, Unreadable):
        return fd
    try:
        data = os.read(fd, MAX_BYTES + 1)
    except OSError as error:
        return Unreadable(f"read failed: {error.strerror}")
    finally:
        os.close(fd)
    if len(data) > MAX_BYTES:
        return Unreadable("over the size cap")
    return parse(data.decode("utf-8", errors="replace"), rows, now=now)  # lossy-ok: display


def log_tail(folder: Path, step: Step, env: Mapping[str, str], cap: int = TAIL) -> str | Unreadable:
    parts = Path(step.log).parts
    fd: int | Unreadable = Unreadable("no log named")
    for names in (parts[-2:], parts[-1:]):
        fd = _open(folder, *names)
        if not isinstance(fd, Unreadable):
            break
    if isinstance(fd, Unreadable):
        return fd
    try:
        size = os.fstat(fd).st_size
        os.lseek(fd, max(0, size - cap), os.SEEK_SET)
        raw = os.read(fd, cap)
    except OSError as error:
        return Unreadable(f"read failed: {error.strerror}")
    finally:
        os.close(fd)
    text = raw.decode("utf-8", errors="replace")  # lossy-ok: display
    if size > cap and "\n" in text:
        text = text.split("\n", 1)[1]
    return redact(_CONTROL.sub("", text), env)


def stats(rows: Sequence[Mapping[str, object]], *, last: int = 10) -> list[Stat]:
    ran: dict[str, list[tuple[float, bool]]] = {}
    for row in rows:
        name, status, secs = row.get("step"), row.get("status"), _finite(row.get("seconds"))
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
