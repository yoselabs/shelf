"""The parent-death watcher: children of a supervisor that dies by SIGKILL do not live on.

A kernel closes a dead process's descriptors, so a pipe is the signal: the supervisor holds the write end and sends each
child's identity (``pid start``); the watcher, a process of its own, reads until EOF and then stops every registered child
that still has the recorded start token. Nothing polls, and a recycled pid is never signalled.
"""

from __future__ import annotations

import os
import sys
from typing import IO, TYPE_CHECKING

from stream_proc import spawn_leader, stop_pid, stop_tree

if TYPE_CHECKING:
    from stream_proc import MeasuredPopen

# The supervisor is already dead, so no orderly stop is left to protect: a child that ignores SIGTERM is SIGKILLed after this.
GRACE = 0.1


class Watcher:
    """The supervisor's end: a watcher process and the pipe to it. Respawned by :meth:`ensure` if it dies."""

    def __init__(self) -> None:
        self._known: list[tuple[int, str]] = []
        self._child: MeasuredPopen | None = None
        self._pipe: IO[bytes] | None = None
        self.ensure()

    def ensure(self) -> None:
        """Start the watcher when it is not running, telling it every child registered so far."""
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
        """Add a child; from now on the watcher stops it if this process dies."""
        self._known.append((pid, start))
        self._send(pid, start)

    def close(self) -> None:
        """Let the watcher go: it stops what is still alive of the registered children (nothing, after an orderly stop)."""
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
    """Read ``pid start`` lines until EOF, then stop every one of them that is still the recorded process.

    A child that ends on SIGTERM costs nothing; one that ignores it costs ``GRACE``, so a few stubborn ones stay inside 2 s.
    """
    known = []
    for line in source:
        pid, _, start = line.decode().strip().partition(" ")
        known.append((int(pid), start))
    for pid, start in known:
        stop_pid(pid, start, grace=GRACE, prove=1.0)


def run(fd: int) -> int:
    """The ``watch`` verb: ``fd`` is the read end of the pipe the supervisor holds the other end of."""
    with os.fdopen(fd, "rb") as source:
        watch(source)
    return 0
