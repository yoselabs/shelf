"""The gate's heartbeat: a line for a step silent too long, and the cut every printed line gets."""

from __future__ import annotations

import threading
import time
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Callable

__all__ = ["HEARTBEAT", "LINE_CAP", "Beat", "cut"]

LINE_CAP = 200


def cut(line: str) -> str:
    return line if len(line) <= LINE_CAP else line[: LINE_CAP - 1] + "…"


HEARTBEAT = 30.0  # seconds a running step may be silent before the gate says it is still running


class Beat:
    """Says, per running step, that it is still running: after `every` seconds without output, then every `every` seconds."""

    def __init__(self, every: float, say: Callable[[str], None]) -> None:
        self.every, self.say = every, say
        self.lock = threading.Lock()
        self.live: dict[str, list[float]] = {}  # name -> [started, last output, last heartbeat]
        self.logs: dict[str, str] = {}

    def start(self, name: str, log: str) -> None:
        now = time.monotonic()
        with self.lock:
            self.live[name] = [now, now, now]
            self.logs[name] = log

    def heard(self, name: str) -> None:
        with self.lock:
            if name in self.live:
                self.live[name][1] = time.monotonic()

    def stop(self, name: str) -> None:
        with self.lock:
            self.live.pop(name, None)

    def due(self) -> list[str]:
        now, lines = time.monotonic(), list[str]()
        with self.lock:
            for name, (started, last, beat) in self.live.items():
                if now - max(last, beat) >= self.every:
                    self.live[name][2] = now
                    lines.append(
                        f"gate {name}: still running {now - started:.0f}s, last output {now - last:.0f}s ago | log {self.logs[name]}"
                    )
        return lines

    def loop(self, done: threading.Event) -> None:
        while not done.wait(max(0.05, min(1.0, self.every / 4))):
            for line in self.due():
                self.say(cut(line))
