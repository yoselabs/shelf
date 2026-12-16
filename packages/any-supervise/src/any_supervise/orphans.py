"""Stop the workers whose launcher is gone: a launcher killed by SIGKILL leaves its worker editing the tree."""

from __future__ import annotations

import enum
from dataclasses import dataclass

from stream_proc import alive, stop_pid


@dataclass(frozen=True, slots=True)
class Identity:
    """A process by pid and start token, so a recycled pid is never taken for it."""

    pid: int
    start: str


@dataclass(frozen=True, slots=True)
class Pair:
    """A worker and the launcher that started it, recorded when the worker started."""

    name: str
    launcher: Identity
    worker: Identity


class Verdict(enum.StrEnum):
    KEPT = "kept"  # the launcher is alive: not an orphan
    GONE = "gone"  # the worker is not running as recorded: nothing to stop
    REAPED = "reaped"  # the launcher was gone and the worker was stopped
    SURVIVED = "survived"  # the worker was signalled and is still alive


@dataclass(frozen=True, slots=True)
class Reaped:
    name: str
    verdict: Verdict
    survivors: tuple[int, ...] = ()


def reap_orphans(pairs: list[Pair], *, grace: float = 5.0) -> tuple[Reaped, ...]:
    """Stop every worker in ``pairs`` whose launcher is gone, and only a worker still running as recorded.

    Identity is pid plus start token on both sides: a launcher whose pid was recycled is gone, a worker whose pid was
    recycled is not touched. The stop covers the worker's whole tree (``stream_proc.stop_pid``).
    """
    return tuple(_reap(pair, grace) for pair in pairs)


def _reap(pair: Pair, grace: float) -> Reaped:
    if alive(pair.launcher.pid, pair.launcher.start):
        return Reaped(pair.name, Verdict.KEPT)
    if not alive(pair.worker.pid, pair.worker.start):
        return Reaped(pair.name, Verdict.GONE)
    survivors = stop_pid(pair.worker.pid, pair.worker.start, grace=grace)
    return Reaped(pair.name, Verdict.SURVIVED if survivors else Verdict.REAPED, survivors)
