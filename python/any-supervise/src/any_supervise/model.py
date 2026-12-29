from __future__ import annotations

import dataclasses
import enum
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path


class SuperviseError(Exception):
    pass


class SpecError(SuperviseError):
    pass


class StateError(SuperviseError):
    pass


class BusyError(SuperviseError):
    pass


class StartFailedError(SuperviseError):
    pass


class VersionProbeError(SuperviseError):
    pass


class UnknownNameError(SuperviseError):
    pass


class StopFailedError(SuperviseError):
    def __init__(self, replica: str, survivors: tuple[int, ...]) -> None:
        super().__init__(f"{replica}: still alive after SIGKILL: pids {list(survivors)}")
        self.replica = replica
        self.survivors = survivors


class ReplacementDiedError(SuperviseError):
    def __init__(self, replica: str, log: Path) -> None:
        super().__init__(f"{replica}: the replacement died within its settle time; see {log}")
        self.replica = replica
        self.log = log


class State(enum.StrEnum):
    RUNNING = "running"
    STALE = "stale"
    DEAD = "dead"
    MISSING = "missing"
    ORPHAN = "orphan"


@dataclasses.dataclass(frozen=True, slots=True)
class Worker:
    name: str
    command: tuple[str, ...]
    count: int
    cwd: Path
    log: Path
    env: Mapping[str, str]
    env_pass: tuple[str, ...]
    stop_timeout_s: float


@dataclasses.dataclass(frozen=True, slots=True)
class Replica:
    worker: Worker
    index: int

    @property
    def name(self) -> str:
        return f"{self.worker.name}-{self.index}"

    @property
    def argv(self) -> tuple[str, ...]:
        return tuple(a.replace("{index}", str(self.index)).replace("{count}", str(self.worker.count)) for a in self.worker.command)

    @property
    def log(self) -> Path:
        return self.worker.log / f"{self.name}.log"


@dataclasses.dataclass(frozen=True, slots=True)
class Spec:
    path: Path
    state: Path
    version_cmd: tuple[str, ...]
    version_cwd: Path
    workers: tuple[Worker, ...]

    @property
    def replicas(self) -> tuple[Replica, ...]:
        return tuple(Replica(w, i) for w in self.workers for i in range(1, w.count + 1))

    def select(self, name: str) -> tuple[Replica, ...]:
        found = tuple(r for r in self.replicas if name in {r.worker.name, r.name})
        if not found:
            msg = f"{name!r} is neither a worker nor a replica of {self.path}"
            raise UnknownNameError(msg)
        return found


@dataclasses.dataclass(frozen=True, slots=True)
class Record:
    name: str
    pid: int
    start: str
    argv: tuple[str, ...]
    version: str
    started_at: float


@dataclasses.dataclass(frozen=True, slots=True)
class ReplicaStatus:
    name: str
    state: State
    pid: int | None
    version: str | None
    current: str
    started_at: float | None


@dataclasses.dataclass(frozen=True, slots=True)
class Started:
    name: str
    pid: int
    version: str


@dataclasses.dataclass(frozen=True, slots=True)
class Rolled:
    name: str
    old_pid: int | None
    new_pid: int
    version: str


@dataclasses.dataclass(frozen=True, slots=True)
class Stopped:
    name: str
    pid: int
    was_running: bool
