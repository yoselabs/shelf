"""The vocabulary: an entry, its states, what the world says, and what this package refuses."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum


class AnyOutboxError(Exception):
    """Root of the failures this package raises itself."""


class InTransactionError(AnyOutboxError):
    """An outbox step that must be its own short transaction, or an action, was reached inside an open write transaction."""


class IntentExistsError(AnyOutboxError):
    """An entry with this key is already recorded; nothing was written."""


class State(StrEnum):
    """PENDING: intent recorded, owner acting. UNCERTAIN: the world could not say. DONE: it happened. RELEASED: it did not."""

    PENDING = "pending"
    UNCERTAIN = "uncertain"
    DONE = "done"
    RELEASED = "released"


class Observed(StrEnum):
    """What the world says about an entry's action when reconciliation asks it."""

    HAPPENED = "happened"
    ABSENT = "absent"
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class Entry:
    """One recorded action. `owner` and `payload` are the application's own text and JSON value; `rev` is the compare-and-swap token."""

    key: str
    kind: str
    state: State
    owner: str
    payload: object
    result: object = None
    rev: int = 0
