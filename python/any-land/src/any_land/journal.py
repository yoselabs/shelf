from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

import process_lock
from jsonl_log import Jsonl

from any_land.model import Event, FullGreen
from any_land.policy import Policy

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path

__all__ = ["FeatureLog", "FeatureState", "Merge", "Sub", "check_name", "fold"]

_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
_OUTCOMES = {"merged", "synced", "conflict", "sync_conflict", "red", "held", "superseded"}
_LOCK_WAIT_S = 60.0


def check_name(name: str) -> str:
    if not _NAME.fullmatch(name) or ".." in name or name.endswith(".lock"):
        msg = f"not a usable feature name: {name!r}"
        raise ValueError(msg)
    return name


class FeatureLog:
    def __init__(self, root: Path) -> None:
        self._dir = root / "journal"

    def features(self) -> tuple[str, ...]:
        if not self._dir.exists():
            return ()
        return tuple(sorted(path.stem for path in self._dir.glob("*.jsonl")))

    def exists(self, feature: str) -> bool:
        return (self._dir / f"{check_name(feature)}.jsonl").exists()

    def append(self, feature: str, kind: str, at: float, data: Mapping[str, object]) -> Event:
        self._dir.mkdir(parents=True, exist_ok=True)
        path = self._dir / f"{check_name(feature)}.jsonl"
        with process_lock.ProcessLock.acquire(self._dir / f"{feature}.lock", timeout=_LOCK_WAIT_S):
            log = Jsonl(path)
            last = log.tail(1)
            previous = _event(feature, last[0].data) if last else None
            seq = previous.seq + 1 if previous else 1
            log.append({"seq": seq, "kind": kind, "at": at, "data": dict(data)})
        return Event(seq, kind, feature, at, dict(data))

    def read(self, feature: str, after: int = 0) -> tuple[Event, ...]:
        path = self._dir / f"{check_name(feature)}.jsonl"
        if not path.exists():
            return ()
        entries, _ = Jsonl(path).read_from(0)
        events = (_event(feature, entry.data) for entry in entries)
        return tuple(event for event in events if event is not None and event.seq > after)


def _event(feature: str, raw: Mapping[str, object]) -> Event | None:
    seq, kind, at, data = raw.get("seq"), raw.get("kind"), raw.get("at"), raw.get("data")
    if not isinstance(seq, int) or not isinstance(kind, str) or not isinstance(at, int | float) or not isinstance(data, dict):
        return None
    return Event(seq, kind, feature, float(at), data)


@dataclass(frozen=True)
class Sub:
    seq: int
    task: str
    head: str
    started_from: str
    ref: str
    sync: bool = False


@dataclass(frozen=True)
class Merge:
    sha: str
    seq: int


@dataclass
class FeatureState:
    opened: bool = False
    base: str = ""
    base_branch: str = ""
    base_from: str = ""
    feature: str = ""
    policy: Policy = field(default_factory=Policy)
    subs: dict[int, Sub] = field(default_factory=dict)
    outcome: dict[int, str] = field(default_factory=dict)
    merged: dict[str, Merge] = field(default_factory=dict)
    since_green: list[tuple[str, str]] = field(default_factory=list)
    suspects: set[str] = field(default_factory=set)
    last_green: FullGreen | None = None
    last_tried_tip: str = ""
    red_tip: str = ""
    red_seen: frozenset[int] = frozenset()
    last_full_at: float = 0.0
    paused: bool = False
    closed: bool = False
    seq: int = 0

    def queue(self) -> list[Sub]:
        pending = [sub for sub in self.subs.values() if sub.seq not in self.outcome]
        latest: dict[str, Sub] = {}
        for sub in sorted(pending, key=lambda s: s.seq):
            latest[sub.task] = sub
        return sorted(latest.values(), key=lambda s: s.seq)

    def sync_pending(self) -> bool:
        return any(sub.sync for sub in self.queue())


SYNC = "@sync"


def fold(events: tuple[Event, ...]) -> FeatureState:
    state = FeatureState()
    for event in events:
        state.seq = event.seq
        _apply(state, event)
    return state


def _text(data: Mapping[str, object], key: str) -> str:
    value = data.get(key, "")
    return value if isinstance(value, str) else ""


def _apply(state: FeatureState, event: Event) -> None:
    data = event.data
    kind = event.kind
    handler = _HANDLERS.get(kind)
    if handler is not None:
        handler(state, event)
    if kind in _OUTCOMES:
        submission = data.get("submission")
        if isinstance(submission, int):
            state.outcome[submission] = kind
    if kind in {"merged", "synced"}:
        task = _text(data, "task")
        noop = bool(data.get("noop"))
        state.merged[task] = Merge("" if noop else _text(data, "merge_sha"), event.seq)
        if not noop:
            state.since_green.append((task, _text(data, "merge_sha")))
        state.suspects.discard(task)


def _opened(state: FeatureState, event: Event) -> None:
    state.opened = True
    state.base = _text(event.data, "base")
    state.base_branch = _text(event.data, "base_branch")
    state.base_from = _text(event.data, "base_from")
    state.feature = event.feature
    state.policy = Policy.from_data(event.data.get("policy"))
    state.last_full_at = event.at


def _submitted(state: FeatureState, event: Event) -> None:
    data = event.data
    sync = data.get("sync") is True
    state.subs[event.seq] = Sub(event.seq, _text(data, "task"), _text(data, "head"), _text(data, "started_from"), _text(data, "ref"), sync)


def _full_green(state: FeatureState, event: Event) -> None:
    state.last_green = FullGreen(_text(event.data, "tip"), _text(event.data, "tree"), event.at)
    state.since_green = []
    state.last_tried_tip = _text(event.data, "tip")
    state.last_full_at = event.at


def _red_tip(state: FeatureState, event: Event) -> None:
    state.last_tried_tip = _text(event.data, "tip")
    state.last_full_at = event.at


def _tip_red(state: FeatureState, event: Event) -> None:
    _red_tip(state, event)
    state.red_tip = _text(event.data, "tip")
    seen = event.data.get("submissions", [])
    numbers: list[object] = list(seen) if isinstance(seen, list) else []
    state.red_seen = frozenset(n for n in numbers if isinstance(n, int))


def _culprit(state: FeatureState, event: Event) -> None:
    state.suspects.add(_text(event.data, "task"))


def _reverted(state: FeatureState, event: Event) -> None:
    task = _text(event.data, "task")
    state.merged.pop(task, None)
    state.suspects.discard(task)
    state.since_green.append((f"revert:{task}", _text(event.data, "revert_sha")))


def _paused(state: FeatureState, _event: Event) -> None:
    state.paused = True


def _resumed(state: FeatureState, _event: Event) -> None:
    state.paused = False


def _closed(state: FeatureState, _event: Event) -> None:
    state.closed = True


_HANDLERS = {
    "opened": _opened,
    "submitted": _submitted,
    "full_green": _full_green,
    "full_red": _red_tip,
    "tip_red": _tip_red,
    "culprit": _culprit,
    "reverted": _reverted,
    "paused": _paused,
    "resumed": _resumed,
    "closed": _closed,
}
