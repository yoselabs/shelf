"""Stall detection: the alarm is the absence of progress, not the presence of errors.

A loop that runs green and produces nothing looks healthy to any check that hunts for failures. So the question asked here
is "did anything advance in the window?", answered from a record of marks and a clock the caller injects. Nothing here reads
a file, a process or the real time. Stdlib only.

When nothing advanced, the verdict says why it is quiet: `STARVED` (every turn found nothing to do, healthy) or `BROKEN`
(work existed and nothing advanced, or nobody reported at all). A window that mixes the two is `BROKEN`: the least informative
turn must not produce the least alarming verdict. Silence is never read as idle.
"""

from __future__ import annotations

import math
from collections import Counter, deque
from collections.abc import Callable, Iterable
from dataclasses import dataclass, replace
from enum import StrEnum

Clock = Callable[[], float]
"""A monotonic seconds reading (`time.monotonic`, or a fake)."""

__all__ = ["Clock", "Health", "Mark", "Reading", "Stall", "Verdict", "assess"]


class Mark(StrEnum):
    """What one turn amounted to. `ADVANCED` is the only progress."""

    ADVANCED = "advanced"
    IDLE = "idle"  # there was nothing to do
    STUCK = "stuck"  # work existed (or the turn failed or never reported) and nothing advanced


class Health(StrEnum):
    """One field, not a `stalled` flag beside a `starved` one: a reader cannot check one and miss the other."""

    OK = "ok"
    STARVED = "starved"
    BROKEN = "broken"
    UNKNOWN = "unknown"  # watched for less than the window and nothing advanced yet


@dataclass(frozen=True, slots=True)
class Reading:
    """One turn's mark and the clock reading it was taken at."""

    at: float
    mark: Mark


@dataclass(frozen=True, slots=True)
class Verdict:
    """What the detector saw; an alarm that says only "stalled" invites dismissal."""

    health: Health
    window_s: float
    advanced: int
    idle: int
    stuck: int
    last_advance_at: float | None

    @property
    def alarming(self) -> bool:
        """Only `BROKEN` demands action. `STARVED` is quiet by design and `UNKNOWN` is not yet a verdict."""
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
    return Health.BROKEN  # a stuck mark, or no mark at all: silence is a gap, not idleness


def assess(readings: Iterable[Reading], *, now: float, window_s: float, watching_since: float) -> Verdict:
    """Judge the readings in `[now - window_s, now]`; `last_advance_at` looks at every reading given, window or not.

    `watching_since` is when observation began: until a full window has been watched, no progress is `UNKNOWN`, not broken.
    """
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
    """A held detector: report each turn with `advanced`, `idle` or `stuck`, ask for the verdict. Time comes from the injected `clock`."""

    def __init__(self, clock: Clock, *, window_s: float) -> None:
        self._clock = clock
        self._window_s = _checked(window_s)
        self._since = clock()
        self._recent: deque[Reading] = deque()
        self._last_advance_at: float | None = None

    def advanced(self) -> None:
        """A turn made progress."""
        self._note(Mark.ADVANCED)

    def idle(self) -> None:
        """A turn found nothing to do."""
        self._note(Mark.IDLE)

    def stuck(self) -> None:
        """A turn had work (or failed, or never reported) and nothing advanced."""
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
