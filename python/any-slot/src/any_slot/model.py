from __future__ import annotations

import time
from dataclasses import dataclass, field
from enum import Enum
from typing import TYPE_CHECKING, Literal, Protocol

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    from any_slot.writers import Writers

__all__ = ["Check", "Claim", "Config", "Preparer", "ProbeResult", "Save", "SavedWork", "SlotInfo", "State"]

type State = Literal["unprepared", "ready", "acquired", "dirty", "broken"]
type Blame = Literal["slot", "repo", "environment", "unknown"]


class Save(Enum):
    PAUSE = "pause"
    KEEP = "keep"


@dataclass(frozen=True, slots=True)
class SlotInfo:
    name: str
    path: Path
    state: State
    owner: str = ""
    ticket: str = ""
    files: tuple[str, ...] = ()
    why: str = ""


@dataclass(frozen=True, slots=True)
class SavedWork:
    ref: str
    ticket: str
    run: str
    kind: str
    base: str
    created: float
    finished: bool


@dataclass(frozen=True, slots=True)
class Check:
    ok: bool
    kind: Blame = "unknown"
    output: str = ""


@dataclass(frozen=True, slots=True)
class ProbeResult:
    ok: bool
    step: str
    output: str
    prepare_s: float
    ready_s: float


class Preparer(Protocol):
    @property
    def inputs(self) -> tuple[str, ...]: ...

    @property
    def probe(self) -> bool: ...

    def prepare(self, path: Path) -> Check: ...

    def ready(self, path: Path) -> Check: ...


@dataclass(frozen=True, slots=True)
class Claim:
    name: str
    path: Path
    owner: str
    ticket: str
    at: str
    fresh: bool = False


def _nothing(_point: str) -> None:
    return None


@dataclass(frozen=True, slots=True, kw_only=True)
class Config:
    root: Path | None = None
    state: Path | None = None
    max_slots: int = 2
    max_broken: int = 3
    max_kept: int = 5
    min_free_gb: float = 20.0
    pinned: bool = False
    also_save: tuple[str, ...] = ()
    breaker_limit: int = 2
    breaker_window_s: float = 3600.0
    lock_wait_s: float = 60.0
    clock: Callable[[], float] = time.time
    disk_free: Callable[[Path], float] | None = None
    point: Callable[[str], None] = _nothing
    writers: Writers | None = field(default=None, compare=False)
