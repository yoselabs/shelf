from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from git_porcelain.api_results import Sha


class DeliveryHow(StrEnum):
    PUSHED = "pushed"
    ALREADY = "already"


@dataclass(frozen=True)
class Delivered:
    how: DeliveryHow
    tip: Sha


@dataclass(frozen=True)
class AtBase:
    pass


@dataclass(frozen=True)
class Moved:
    tip: Sha


@dataclass(frozen=True)
class NoTarget:
    pass


@dataclass(frozen=True)
class Gone:
    pass


@dataclass(frozen=True)
class Refused:
    tail: str


@dataclass(frozen=True)
class HookRefused:
    tail: str


@dataclass(frozen=True)
class Unreachable:
    tail: str


Observed = Delivered | AtBase | Moved | NoTarget | Gone

Outcome = Delivered | Moved | NoTarget | Gone | Refused | HookRefused | Unreachable
