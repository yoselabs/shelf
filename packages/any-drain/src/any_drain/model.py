"""The vocabulary: the gate's phases, what a liveness probe says, how a drain ends, and what it refuses."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import TYPE_CHECKING

from any_outbox import AnyOutboxError

if TYPE_CHECKING:
    from any_outbox import Entry


class AnyDrainError(AnyOutboxError):
    """Root of the failures this package raises itself."""


class GateClosedError(AnyDrainError):
    """New work was refused: a drain was requested (or the gate generation moved). Nothing was recorded."""


class Phase(StrEnum):
    """OPEN: new work is admitted. DRAINING: refused, running work finishing. COMPLETE: idle was verified; only `reopen` leaves it."""

    OPEN = "open"
    DRAINING = "draining"
    COMPLETE = "complete"


class Seen(StrEnum):
    """What a liveness probe says about an owner: running, gone for good, or it cannot tell (never treated as gone)."""

    ALIVE = "alive"
    GONE = "gone"
    UNKNOWN = "unknown"


class Conclusion(StrEnum):
    """WAITING: work remains. COMPLETE: idle verified. REFUSED: boundary moved. UNAVAILABLE: not verifiable."""

    WAITING = "waiting"
    COMPLETE = "complete"
    REFUSED = "refused"
    UNAVAILABLE = "unavailable"


@dataclass(frozen=True)
class Boundary:
    """The gate's row: `generation` rises with every request and every reopen, so an old scheduler cannot resume."""

    generation: int
    phase: Phase


@dataclass(frozen=True)
class Worker:
    """Running work: a `subject` the application names, and the `owner` text its liveness probe understands."""

    subject: str
    owner: str


@dataclass(frozen=True)
class Result:
    """One observation. `error` is the storage failure behind UNAVAILABLE, kept as the cause rather than flattened to text."""

    conclusion: Conclusion
    generation: int | None = None
    active: tuple[Worker, ...] = ()
    uncertain: tuple[Worker, ...] = ()
    unresolved: tuple[Entry, ...] = ()
    error: Exception | None = None
