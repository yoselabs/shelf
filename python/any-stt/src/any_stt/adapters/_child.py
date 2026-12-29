from __future__ import annotations

import os
import subprocess
import tempfile
import time
from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol

from stream_proc import group_rss, peak_bytes, popen_held, stop_tree

from any_stt.guard import MemoryBudgetError

if TYPE_CHECKING:
    import resource
    from collections.abc import Sequence
    from pathlib import Path

_GB = 1e9
_TAIL = 400
_WATCH_EVERY = 0.5
_GRACE = 1.0


@dataclass(frozen=True, slots=True)
class ChildResult:
    returncode: int
    seconds: float
    peak_gb: float
    stderr_tail: str


class Runner(Protocol):
    def __call__(self, args: Sequence[str | Path], *, timeout: float | None, budget_gb: float | None) -> ChildResult: ...


def run_child(args: Sequence[str | Path], *, timeout: float | None, budget_gb: float | None = None) -> ChildResult:
    started = time.monotonic()
    with tempfile.TemporaryFile() as err, tempfile.TemporaryFile() as out:
        process, hold = popen_held([str(a) for a in args], stdout=out, stderr=err, start_new_session=True)
        try:
            hold.replay()
            _, status, usage = _wait4(process, timeout, budget_gb)
        except BaseException:
            stop_tree(process, grace=_GRACE)
            raise
        err.seek(0)
        # lossy-ok: display
        tail = err.read()[-_TAIL:].decode("utf-8", "replace")
    return ChildResult(os.waitstatus_to_exitcode(status), time.monotonic() - started, peak_bytes(usage) / _GB, tail)


def _wait4(process: subprocess.Popen[bytes], timeout: float | None, budget_gb: float | None) -> tuple[int, int, resource.struct_rusage]:
    deadline = None if timeout is None else time.monotonic() + timeout
    next_look = time.monotonic()
    while True:
        pid, status, usage = os.wait4(process.pid, os.WNOHANG)
        if pid:
            process.returncode = 0
            return pid, status, usage
        if deadline is not None and time.monotonic() > deadline:
            raise subprocess.TimeoutExpired(str(process.args), timeout or 0.0)
        if budget_gb is not None and time.monotonic() >= next_look:
            next_look = time.monotonic() + _WATCH_EVERY
            used = _group_gb(process.pid)
            if used > budget_gb:
                message = f"child group is using {used:.2f} GB, over the {budget_gb:.2f} GB budget: killed"
                raise MemoryBudgetError(message)
        time.sleep(0.02)


def _group_gb(pgid: int) -> float:
    return group_rss(pgid) / _GB
