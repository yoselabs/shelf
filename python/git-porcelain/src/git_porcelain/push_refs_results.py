from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class RefLease:
    ref: str
    new: str | None
    expected: str | None


@dataclass(frozen=True)
class RefPush:
    ref: str
    new: str


@dataclass(frozen=True)
class RefTaken:
    ref: str


@dataclass(frozen=True)
class RefRefused:
    ref: str
    reason: str


type PushEdit = RefLease | RefPush
type RefOutcome = RefTaken | RefRefused
