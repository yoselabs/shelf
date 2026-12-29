from __future__ import annotations

import contextlib
import os
import signal
import subprocess
import sys
import threading
from typing import TYPE_CHECKING, Any, Literal, Self, override

if TYPE_CHECKING:
    import resource
    from collections.abc import Callable
    from types import FrameType, TracebackType

HELD = (signal.SIGTERM, signal.SIGINT)


class TermHold:
    def __init__(self) -> None:
        self.old: dict[int, Callable[[int, FrameType | None], object]] = {}
        self.held: list[int] = []

    def __enter__(self) -> Self:
        self.old = {}
        self.held = []
        if threading.current_thread() is threading.main_thread():
            for signum in HELD:
                old = signal.getsignal(signum)
                if callable(old):
                    self.old[signum] = old
                    signal.signal(signum, self._note)
        return self

    def __exit__(self, kind: type[BaseException] | None, value: BaseException | None, tb: TracebackType | None) -> Literal[False]:
        if kind is not None:
            self.replay()
        return False

    def _note(self, signum: int, _frame: FrameType | None) -> None:
        if signum not in self.held:
            self.held.append(signum)

    def release(self) -> None:
        for signum, old in self.old.items():
            signal.signal(signum, old)

    def replay(self) -> None:
        self.release()
        held = self.held
        self.held = []
        for signum in held:
            self.old[signum](signum, None)


_RSS_UNIT = 1 if sys.platform == "darwin" else 1024


def peak_bytes(usage: resource.struct_rusage) -> int:
    return usage.ru_maxrss * _RSS_UNIT


class MeasuredPopen(subprocess.Popen[bytes]):
    peak_rss: int | None = None

    def _reap(self, pid: int, flags: int) -> tuple[int, int]:
        pid, status, usage = os.wait4(pid, flags)
        if pid == self.pid:
            self.peak_rss = peak_bytes(usage)
        return pid, status

    def _try_wait(self, wait_flags: int) -> tuple[int, int]:
        try:
            return self._reap(self.pid, wait_flags)
        except ChildProcessError:
            return self.pid, 0

    @override
    def poll(self) -> int | None:
        if self.returncode is None:
            with contextlib.suppress(subprocess.TimeoutExpired):
                self.wait(timeout=0)
        return self.returncode


def popen_held(*args: Any, **kwargs: Any) -> tuple[MeasuredPopen, TermHold]:  # pyrefly: ignore[explicit-any]
    with TermHold() as hold:
        return MeasuredPopen(*args, **kwargs), hold
