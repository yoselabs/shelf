"""A fake clock for tests of code that takes `clock` and `wait`: waiting advances time, nothing really sleeps."""

from __future__ import annotations


class FakeClock:
    """`clock()` reads `now`; `wait(seconds)` advances it and records the call in `waits`; `advance` moves it by hand."""

    def __init__(self, now: float = 1000.0) -> None:
        self.now = now
        self.waits: list[float] = []

    def clock(self) -> float:
        return self.now

    async def wait(self, seconds: float) -> None:
        self.waits.append(seconds)
        self.now += seconds

    def advance(self, seconds: float) -> None:
        self.now += seconds
