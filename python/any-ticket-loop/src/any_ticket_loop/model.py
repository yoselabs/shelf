from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Literal, Protocol

if TYPE_CHECKING:
    from any_tracker import Held

RowState = Literal["claiming", "launching", "running", "waiting", "landing", "closing", "parking"]


@dataclass(frozen=True)
class Running:
    pass


@dataclass(frozen=True)
class Done:
    summary: str = ""


@dataclass(frozen=True)
class Failed:
    reason: str
    retry: bool = True


@dataclass(frozen=True)
class Quota:
    until: float
    reason: str = ""


@dataclass(frozen=True)
class Gone:
    reason: str = "the run vanished"


Outcome = Running | Done | Failed | Quota | Gone


@dataclass(frozen=True)
class Landed:
    ok: bool
    reason: str = ""


class Runner(Protocol):
    """Owns processes. `launch` is idempotent by `run_id`: a run that is alive is adopted, never doubled."""

    def launch(self, task: Held, run_id: str, *, resume: bool) -> None: ...

    def poll(self, run_id: str, /) -> Outcome: ...

    def stop(self, run_id: str, /) -> None: ...


class Landing(Protocol):
    """Decides whether a finished run counts. Must be idempotent by (task key, run id): it can be asked again after a kill."""

    def land(self, task: Held, done: Done, run_id: str) -> Landed: ...


@dataclass(frozen=True)
class Row:
    key: str
    id: str
    state: RowState
    attempt: int = 1
    wakes: int = 0
    wake_at: float = 0.0
    note: str = ""

    @property
    def run_id(self) -> str:
        return f"{self.key}#{self.attempt}"


@dataclass(frozen=True)
class State:
    rows: dict[str, Row] = field(default_factory=dict)
    streak: int = 0


@dataclass(frozen=True)
class Report:
    started: tuple[str, ...] = ()
    closed: tuple[str, ...] = ()
    parked: tuple[str, ...] = ()
    waiting: tuple[str, ...] = ()
    lost: tuple[str, ...] = ()
    errors: tuple[str, ...] = ()


@dataclass(frozen=True)
class Status:
    rows: tuple[Row, ...]
    slots: int
    halted: bool
    draining: bool
    streak: int

    @property
    def free(self) -> int:
        return max(0, self.slots - len(self.rows))
