"""The machine's load average over a run: at the start, at the end, and the highest sample between (shelf-wofp).

A time-budget failure at load 7-13 reads very differently from one on a quiet box; the start sample alone cannot tell them apart.
"""

from __future__ import annotations

import os
import threading

__all__ = ["LoadWatch", "one_minute"]

EVERY = 5.0  # seconds between samples while a run goes


def one_minute() -> float | None:
    """The 1-minute load average; None where the platform has none."""
    try:
        return round(os.getloadavg()[0], 2)
    except OSError:
        return None


class LoadWatch:
    """Samples the load every `EVERY` seconds from `begin` to `end`; `start`, `end` and `top` read back."""

    def __init__(self) -> None:
        self.start = self.end = self.top = one_minute() or 0.0
        self._done = threading.Event()
        self._thread = threading.Thread(target=self._loop, daemon=True)

    def begin(self) -> None:
        self._thread.start()

    def sample(self) -> float:
        self.end = now = one_minute() or 0.0
        self.top = max(self.top, now)
        return now

    def _loop(self) -> None:
        while not self._done.wait(EVERY):
            self.sample()

    def stop(self) -> None:
        self._done.set()
        self.sample()

    def text(self) -> str:
        self.sample()
        return f"load {self.start:g} -> {self.end:g} (max {self.top:g})"
