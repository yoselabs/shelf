"""The vocabulary: what a failure is, what a row can be, what a count looks like."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum

from any_failure_fp import fingerprint


class Kind(StrEnum):
    """How a failure is treated. Consume it with an exhaustive ``match`` and ``assert_never``."""

    TRANSIENT = "transient"
    PERMANENT = "permanent"
    UNKNOWN = "unknown"


class Status(StrEnum):
    """Row states. There is no running state: a key is being worked exactly while some process holds its flock."""

    PENDING = "pending"
    DONE = "done"
    PERMANENT = "permanent"
    QUARANTINED = "quarantined"
    CANCELLED = "cancelled"


class State(StrEnum):
    """What a key is right now: a stored status, except ``CLAIMED``, which is derived from the key's flock and never stored."""

    PENDING = "pending"
    CLAIMED = "claimed"
    DONE = "done"
    PERMANENT = "permanent"
    QUARANTINED = "quarantined"
    CANCELLED = "cancelled"


class AnyWorkError(Exception):
    """Root of the failures this package raises itself."""


class UnknownPolicyError(AnyWorkError):
    """An item named a retry policy the table was not built with."""


@dataclass(frozen=True)
class Failure:
    kind: Kind
    error: str

    @property
    def fp(self) -> str:
        return fingerprint(self.error)


class ClassifiedError(AnyWorkError):
    """Raised by a handler to end its item with a classified failure."""

    def __init__(self, failure: Failure) -> None:
        super().__init__(failure.error)
        self.failure = failure


@dataclass(frozen=True)
class Item:
    """One thing to do. ``payload`` must be JSON-serialisable; a lower ``priority`` is claimed first."""

    key: str
    kind: str = "default"
    payload: object = None
    priority: int = 0
    retry: str | None = None  # the name of a policy the table was built with; None = the kind's policy, else the default


@dataclass(frozen=True)
class Enqueued:
    """What one ``enqueue`` did, read back inside its transaction: the evidence a feeder prints.

    ``new`` rows were inserted, ``existing`` keys were already there (``new + existing`` is the distinct keys given), ``bumped`` of
    those moved to a more urgent priority. ``states`` counts the given keys by their final status, so "already done" is visible.
    """

    new: int
    existing: int
    bumped: int
    states: dict[str, int] = field(default_factory=dict[str, int])


@dataclass(frozen=True)
class Progress:
    """Row counts. ``done`` is a count of rows, never a process exit or a marker file."""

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
    """One key as a status page shows it. ``state`` is ``CLAIMED`` while some process holds the key's flock."""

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
    """A pending key that nobody was working is now terminally ``cancelled``."""

    key: str


@dataclass(frozen=True)
class CancelRequested:
    """The key is being worked: the request is recorded in the table and its owner will stop the handler.

    The key ends ``cancelled`` unless the handler completes ok first (then ``done``: its result is committed).
    """

    key: str


@dataclass(frozen=True)
class UnknownKey:
    key: str


@dataclass(frozen=True)
class AlreadyFinal:
    """The key ended before the request: ``status`` is what it ended as (``cancelled`` included)."""

    key: str
    status: Status
