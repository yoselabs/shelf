from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import TYPE_CHECKING

from any_outbox import AnyOutboxError

if TYPE_CHECKING:
    from any_outbox import Entry


class AnyDrainError(AnyOutboxError):
    pass


class GateClosedError(AnyDrainError):
    pass


class Phase(StrEnum):
    OPEN = "open"
    DRAINING = "draining"
    COMPLETE = "complete"


class Seen(StrEnum):
    ALIVE = "alive"
    GONE = "gone"
    UNKNOWN = "unknown"


class Conclusion(StrEnum):
    WAITING = "waiting"
    COMPLETE = "complete"
    REFUSED = "refused"
    UNAVAILABLE = "unavailable"


@dataclass(frozen=True)
class Boundary:
    generation: int
    phase: Phase


@dataclass(frozen=True)
class Worker:
    subject: str
    owner: str


@dataclass(frozen=True)
class Result:
    conclusion: Conclusion
    generation: int | None = None
    active: tuple[Worker, ...] = ()
    uncertain: tuple[Worker, ...] = ()
    unresolved: tuple[Entry, ...] = ()
    error: Exception | None = None
