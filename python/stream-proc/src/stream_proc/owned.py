from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Literal

from stream_proc import proctable
from stream_proc.errors import StreamProcError


@dataclass(frozen=True, slots=True)
class OwnedProcess:
    pid: int
    pgid: int
    start: str
    boot: str

    @classmethod
    def leader(cls, pid: int, start: str, boot: str) -> OwnedProcess:
        return cls(pid, pid, start, boot)


@dataclass(frozen=True, slots=True)
class ProcessObservation:
    kind: Literal["matching", "gone", "different_process", "unknown"]
    identity: OwnedProcess | None = None


class IdentityUnavailableError(StreamProcError):
    pass


def inspect_process(pid: int) -> ProcessObservation:
    boot = proctable.boot_id()
    if boot is None:
        return ProcessObservation("unknown")
    row = proctable.inspect(pid)
    if isinstance(row, str):
        return ProcessObservation(row)
    if proctable.boot_id() != boot:
        return ProcessObservation("unknown")
    if row.state.startswith(("Z", "X")):
        return ProcessObservation("gone")
    return ProcessObservation("matching", OwnedProcess(row.pid, row.pgid, row.start, boot))


def observe_owned(identity: OwnedProcess) -> ProcessObservation:
    boot = proctable.boot_id()
    if boot is None:
        return ProcessObservation("unknown")
    if boot != identity.boot:
        return ProcessObservation("different_process")
    observation = inspect_process(identity.pid)
    current = observation.identity
    if (
        observation.kind == "matching"
        and current is not None
        and (current.pid, current.start, current.boot) != (identity.pid, identity.start, identity.boot)
    ):
        return ProcessObservation("different_process", current)
    return observation


def current_boot() -> str | None:
    return proctable.boot_id()


def this_process() -> OwnedProcess | None:
    return inspect_process(os.getpid()).identity


def observe_tree(process: OwnedProcess) -> Literal["alive", "group_left", "gone", "unknown"]:
    seen = observe_owned(process).kind
    if seen == "matching":
        return "alive"
    boot = proctable.boot_id()
    if boot is None:
        return "unknown"
    if boot != process.boot:
        return "gone"
    if seen in ("different_process", "unknown"):
        return "unknown"
    return "group_left" if proctable.group_alive(process.pgid) else "gone"
