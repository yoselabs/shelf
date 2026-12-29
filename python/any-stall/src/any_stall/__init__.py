from __future__ import annotations

import math
from collections import Counter, deque
from collections.abc import Callable, Iterable
from dataclasses import dataclass, replace
from enum import StrEnum

Clock = Callable[[], float]

__all__ = ["Clock", "Health", "Mark", "Reading", "Stall", "Verdict", "assess"]


class Mark(StrEnum):
    ADVANCED = "advanced"
    IDLE = "idle"
    STUCK = "stuck"


class Health(StrEnum):
    OK = "ok"
    STARVED = "starved"
    BROKEN = "broken"
    UNKNOWN = "unknown"


@dataclass(frozen=True, slots=True)
class Reading:
    at: float
    mark: Mark


@dataclass(frozen=True, slots=True)
class Verdict:
    health: Health
    window_s: float
    advanced: int
    idle: int
    stuck: int
    last_advance_at: float | None

    @property
    def alarming(self) -> bool:
        return self.health is Health.BROKEN


def _checked(window_s: float) -> float:
    if not math.isfinite(window_s) or window_s <= 0:
        message = f"window_s must be a positive finite number of seconds, got {window_s!r}"
        raise ValueError(message)
    return window_s


def _health(advanced: int, idle: int, stuck: int, watched_s: float, window_s: float) -> Health:
    if advanced:
        return Health.OK
    if watched_s < window_s:
        return Health.UNKNOWN
    if idle and not stuck:
        return Health.STARVED
    return Health.BROKEN


def assess(readings: Iterable[Reading], *, now: float, window_s: float, watching_since: float) -> Verdict:
    _checked(window_s)
    start = now - window_s
    last: float | None = None
    counts: Counter[Mark] = Counter()
    for reading in readings:
        if reading.at > now:
            continue
        if reading.mark is Mark.ADVANCED and (last is None or reading.at > last):
            last = reading.at
        if reading.at >= start:
            counts[reading.mark] += 1
    advanced, idle, stuck = counts[Mark.ADVANCED], counts[Mark.IDLE], counts[Mark.STUCK]
    return Verdict(_health(advanced, idle, stuck, now - watching_since, window_s), window_s, advanced, idle, stuck, last)


class Stall:
    def __init__(self, clock: Clock, *, window_s: float) -> None:
        self._clock = clock
        self._window_s = _checked(window_s)
        self._since = clock()
        self._recent: deque[Reading] = deque()
        self._last_advance_at: float | None = None

    def advanced(self) -> None:
        self._note(Mark.ADVANCED)

    def idle(self) -> None:
        self._note(Mark.IDLE)

    def stuck(self) -> None:
        self._note(Mark.STUCK)

    def _note(self, mark: Mark) -> None:
        at = self._clock()
        self._recent.append(Reading(at, mark))
        if mark is Mark.ADVANCED:
            self._last_advance_at = at
        while self._recent and self._recent[0].at < at - self._window_s:
            self._recent.popleft()

    def verdict(self) -> Verdict:
        found = assess(self._recent, now=self._clock(), window_s=self._window_s, watching_since=self._since)
        return replace(found, last_advance_at=self._last_advance_at)
