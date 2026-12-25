from __future__ import annotations

import os
import threading

__all__ = ["LoadWatch", "one_minute"]

EVERY = 5.0


def one_minute() -> float | None:
    try:
        return round(os.getloadavg()[0], 2)
    except OSError:
        return None


class LoadWatch:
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
