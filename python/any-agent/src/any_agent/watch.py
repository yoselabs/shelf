from __future__ import annotations

import time
from typing import TYPE_CHECKING

from any_agent import events as ev
from any_agent._json import record

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

ANSWER_GRACE_S = 120


@record
class Limits:
    first_event_s: float
    silence_s: float
    grace_s: float = ANSWER_GRACE_S

    @classmethod
    def for_harness(cls, kind: str) -> Limits:
        return HARNESS_LIMITS.get(kind, HARNESS_LIMITS["default"])


HARNESS_LIMITS = {
    "default": Limits(first_event_s=120, silence_s=900),
    "codex": Limits(first_event_s=120, silence_s=2400),
    "claude": Limits(first_event_s=120, silence_s=600, grace_s=5),
    "opencode": Limits(first_event_s=120, silence_s=900),
    "pi": Limits(first_event_s=120, silence_s=900),
}


SLEEP_GAP_S = 15
LONG_GAP_S = 1800
BEAT_S = 30


class Turn:
    def __init__(self, grace_s: float = ANSWER_GRACE_S, clock: Callable[[], float] = time.monotonic) -> None:
        self.grace_s, self.clock = grace_s, clock
        self.done_t: float | None = None
        self.open: set[str] = set()
        self.stop: str | None = None

    def finished(self) -> None:
        self.done_t = self.clock()

    def more(self) -> None:
        self.done_t = None

    def tool(self, ident: str | None, open_: bool) -> None:
        if ident is not None:
            (self.open.add if open_ else self.open.discard)(ident)

    def apply(self, events: Sequence[ev.HarnessEvent]) -> None:
        if any(isinstance(e, ev.TurnDone) or (isinstance(e, ev.Msg) and e.final) for e in events):
            self.finished()
        else:
            self.more()
        for e in events:
            if isinstance(e, (ev.Cmd, ev.Tool)):
                self.tool(e.id, True)
            elif isinstance(e, (ev.CmdEnd, ev.ToolEnd)):
                self.tool(e.id, False)

    def verdict(self, wd: Watchdog) -> str | None:
        if self.done_t is not None and self.clock() - self.done_t >= self.grace_s:
            self.stop = "answer"
        return self.stop


def tail(out: str, n: int = 20, width: int = 2000) -> list[str]:
    return [x[:width] for x in out.splitlines()[-n:]]


class Watchdog:
    def __init__(
        self,
        first_event_s: float,
        silence_s: float,
        clock: Callable[[], float] = time.monotonic,
        beat: Callable[[float], None] | None = None,
        wall: Callable[[], float] = time.time,
    ) -> None:
        self.first_event_s, self.silence_s, self.clock, self.beat, self.wall = first_event_s, silence_s, clock, beat, wall
        now = clock()
        self.start = self.last = self.polled = now
        self.events, self.idle_s = 0, 0.0
        self.why: str | None = None
        self._beat_at: float | None = None
        self.gaps: list[float] = []

    def touch(self) -> None:
        now = self.clock()
        if self.events and now - self.last > LONG_GAP_S:
            self.gaps.append(round(now - self.last, 1))
        self.events += 1
        self.last = now
        if self.beat and (self._beat_at is None or now - self._beat_at >= BEAT_S):
            self._beat_at = now
            self.beat(self.wall())

    def poll(self) -> str | None:
        if self.why:
            return self.why
        now = self.clock()
        gap = now - self.polled
        self.polled = now
        if gap > SLEEP_GAP_S:
            self.start += gap
            self.last += gap
        self.idle_s = now - self.last
        if not self.events and now - self.start >= self.first_event_s:
            self.why = "first_event"
        elif self.events and self.idle_s >= self.silence_s:
            self.why = "silence"
        return self.why

    def describe(self) -> str:
        limit = self.first_event_s if self.why == "first_event" else self.silence_s
        return f"no activity for {self.idle_s:g} s (limit {limit:g} s)"
