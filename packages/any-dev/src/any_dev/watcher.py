from __future__ import annotations

import os
import sys
from typing import IO, TYPE_CHECKING

from stream_proc import spawn_leader, stop_pid, stop_tree

if TYPE_CHECKING:
    from stream_proc import MeasuredPopen

GRACE = 0.1


class Watcher:
    def __init__(self) -> None:
        self._known: list[tuple[int, str]] = []
        self._child: MeasuredPopen | None = None
        self._pipe: IO[bytes] | None = None
        self.ensure()

    def ensure(self) -> None:
        if self._child is not None and self._child.poll() is None:
            return
        if self._pipe is not None:
            self._pipe.close()
        read, write = os.pipe()
        try:
            self._child = spawn_leader([sys.executable, "-m", "any_dev", "watch", str(read)], pass_fds=(read,))
        finally:
            os.close(read)
        self._pipe = os.fdopen(write, "wb", buffering=0)
        for pid, start in self._known:
            self._send(pid, start)

    def register(self, pid: int, start: str) -> None:
        self._known.append((pid, start))
        self._send(pid, start)

    def close(self) -> None:
        if self._pipe is not None:
            self._pipe.close()
            self._pipe = None
        if self._child is not None:
            stop_tree(self._child, grace=GRACE + 5)
            self._child = None

    def _send(self, pid: int, start: str) -> None:
        try:
            if self._pipe is not None:
                self._pipe.write(f"{pid} {start}\n".encode())
        except BrokenPipeError:
            self.ensure()


def watch(source: IO[bytes]) -> None:
    known = []
    for line in source:
        pid, _, start = line.decode().strip().partition(" ")
        known.append((int(pid), start))
    for pid, start in known:
        stop_pid(pid, start, grace=GRACE, prove=1.0)


def run(fd: int) -> int:
    with os.fdopen(fd, "rb") as source:
        watch(source)
    return 0
