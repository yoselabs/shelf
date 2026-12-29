from __future__ import annotations

import enum
from dataclasses import dataclass

from stream_proc import alive, stop_pid


@dataclass(frozen=True, slots=True)
class Identity:
    pid: int
    start: str


@dataclass(frozen=True, slots=True)
class Pair:
    name: str
    launcher: Identity
    worker: Identity


class Verdict(enum.StrEnum):
    KEPT = "kept"
    GONE = "gone"
    REAPED = "reaped"
    SURVIVED = "survived"


@dataclass(frozen=True, slots=True)
class Reaped:
    name: str
    verdict: Verdict
    survivors: tuple[int, ...] = ()


def reap_orphans(pairs: list[Pair], *, grace: float = 5.0) -> tuple[Reaped, ...]:
    return tuple(_reap(pair, grace) for pair in pairs)


def _reap(pair: Pair, grace: float) -> Reaped:
    if alive(pair.launcher.pid, pair.launcher.start):
        return Reaped(pair.name, Verdict.KEPT)
    if not alive(pair.worker.pid, pair.worker.start):
        return Reaped(pair.name, Verdict.GONE)
    survivors = stop_pid(pair.worker.pid, pair.worker.start, grace=grace)
    return Reaped(pair.name, Verdict.SURVIVED if survivors else Verdict.REAPED, survivors)
