from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum


class AnyOutboxError(Exception):
    pass


class InTransactionError(AnyOutboxError):
    pass


class IntentExistsError(AnyOutboxError):
    pass


class State(StrEnum):
    PENDING = "pending"
    UNCERTAIN = "uncertain"
    DONE = "done"
    RELEASED = "released"


class Observed(StrEnum):
    HAPPENED = "happened"
    ABSENT = "absent"
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class Entry:
    key: str
    kind: str
    state: State
    owner: str
    payload: object
    result: object = None
    rev: int = 0
