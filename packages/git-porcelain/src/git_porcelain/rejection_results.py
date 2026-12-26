from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from git_porcelain.api_results import Sha


@dataclass(frozen=True)
class Collision:
    names: tuple[str, ...]


@dataclass(frozen=True)
class Satisfied:
    pass


@dataclass(frozen=True)
class Behind:
    tip: Sha


@dataclass(frozen=True)
class Ahead:
    tip: Sha


@dataclass(frozen=True)
class Diverged:
    tip: Sha


@dataclass(frozen=True)
class UnknownHere:
    tip: Sha


@dataclass(frozen=True)
class Policy:
    pass


Explanation = Collision | Satisfied | Behind | Ahead | Diverged | UnknownHere | Policy
