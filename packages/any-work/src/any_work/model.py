from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum

from any_failure_fp import fingerprint


class Kind(StrEnum):
    TRANSIENT = "transient"
    PERMANENT = "permanent"
    UNKNOWN = "unknown"


class Status(StrEnum):
    PENDING = "pending"
    DONE = "done"
    PERMANENT = "permanent"
    QUARANTINED = "quarantined"
    CANCELLED = "cancelled"


class State(StrEnum):
    PENDING = "pending"
    CLAIMED = "claimed"
    DONE = "done"
    PERMANENT = "permanent"
    QUARANTINED = "quarantined"
    CANCELLED = "cancelled"


class AnyWorkError(Exception):
    pass


class UnknownPolicyError(AnyWorkError):
    pass


@dataclass(frozen=True)
class Failure:
    kind: Kind
    error: str

    @property
    def fp(self) -> str:
        return fingerprint(self.error)


class ClassifiedError(AnyWorkError):
    def __init__(self, failure: Failure) -> None:
        super().__init__(failure.error)
        self.failure = failure


@dataclass(frozen=True)
class Item:
    key: str
    kind: str = "default"
    payload: object = None
    priority: int = 0
    retry: str | None = None


@dataclass(frozen=True)
class Enqueued:
    new: int
    existing: int
    bumped: int
    states: dict[str, int] = field(default_factory=dict[str, int])


@dataclass(frozen=True)
class Progress:
    by_status: dict[Status, int]
    by_kind: dict[str, dict[Status, int]] = field(default_factory=dict[str, dict[Status, int]])

    @property
    def total(self) -> int:
        return sum(self.by_status.values())

    @property
    def done(self) -> int:
        return self.by_status[Status.DONE]


@dataclass(frozen=True)
class RetryRow:
    key: str
    kind: str
    attempts: int
    last_error: str | None
    next_try_at: float


@dataclass(frozen=True)
class Row:
    key: str
    kind: str
    state: State
    attempts: int
    last_error: str | None
    priority: int
    next_try_at: float
    cancel_requested: bool


@dataclass(frozen=True)
class Cancelled:
    key: str


@dataclass(frozen=True)
class CancelRequested:
    key: str


@dataclass(frozen=True)
class UnknownKey:
    key: str


@dataclass(frozen=True)
class AlreadyFinal:
    key: str
    status: Status
