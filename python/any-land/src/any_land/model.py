from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal, Protocol

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path

__all__ = [
    "CheckJob",
    "CheckResult",
    "Checks",
    "Event",
    "FeatureClosedError",
    "FullGreen",
    "LandError",
    "NotEnabledError",
    "Receipt",
    "ReservedTaskError",
    "RoundBusyError",
    "SourceUnreadableError",
    "Status",
    "Tier",
    "UnknownCommitError",
    "UnknownFeatureError",
]

Tier = Literal["quick", "full"]


class LandError(Exception):
    pass


class NotEnabledError(LandError):
    pass


class ReservedTaskError(LandError):
    pass


class RoundBusyError(LandError):
    pass


class SourceUnreadableError(LandError):
    pass


class UnknownFeatureError(LandError):
    pass


class FeatureClosedError(LandError):
    pass


class UnknownCommitError(LandError):
    pass


@dataclass(frozen=True)
class CheckJob:
    path: Path
    tier: Tier
    argv: tuple[str, ...]
    only: tuple[str, ...] = ()


@dataclass(frozen=True)
class CheckResult:
    ok: bool
    report: str = ""
    failed: tuple[str, ...] = ()


class Checks(Protocol):
    def run(self, job: CheckJob, /) -> CheckResult: ...


@dataclass(frozen=True)
class Event:
    seq: int
    kind: str
    feature: str
    at: float
    data: Mapping[str, object]


@dataclass(frozen=True)
class Receipt:
    feature: str
    task: str
    seq: int


@dataclass(frozen=True)
class FullGreen:
    tip: str
    tree: str
    at: float


@dataclass(frozen=True)
class Status:
    feature: str
    tip: str
    tip_tree: str
    queue: tuple[str, ...]
    last_full_green: FullGreen | None
    suspects: tuple[str, ...]
    merged: tuple[str, ...]
    paused: bool
    closed: bool
    behind: int
    complete: bool
