"""Boot-aware process identity, read through the process table (`stream_proc.proctable`), which owns the OS."""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Literal

from stream_proc import proctable
from stream_proc.errors import StreamProcError


@dataclass(frozen=True, slots=True)
class OwnedProcess:
    """PID/start/boot identify a process; pgid is observed mutable metadata."""

    pid: int
    pgid: int
    start: str
    boot: str

    @classmethod
    def leader(cls, pid: int, start: str, boot: str) -> OwnedProcess:
        """The identity of a session leader, which `popen_registered` makes of every child: its group id is its pid."""
        return cls(pid, pid, start, boot)


@dataclass(frozen=True, slots=True)
class ProcessObservation:
    kind: Literal["matching", "gone", "different_process", "unknown"]
    identity: OwnedProcess | None = None


class IdentityUnavailableError(StreamProcError):
    """The native identity could not be established; execution is not permitted."""


def inspect_process(pid: int) -> ProcessObservation:
    """Read a complete identity; an unreadable record is never known absence."""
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
    """Match immutable identity, retaining current group metadata, not group ownership proof."""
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
    """This machine's boot id; None when it cannot be read."""
    return proctable.boot_id()


def this_process() -> OwnedProcess | None:
    """The calling process's own identity; None when it cannot be read."""
    return inspect_process(os.getpid()).identity


def observe_tree(process: OwnedProcess) -> Literal["alive", "group_left", "gone", "unknown"]:
    """Is a registered process, with its process group, alive, gone or unknown. Never signals, never matches by name.

    `alive`: the identity matches. `group_left`: the process is gone but a process is left in its group (the caller
    decides: its own agent's group is alive, a foreign caller's is unknown). `gone`: a boot other than the current one
    (its group id names nothing now), or the process is gone and no process is left in its group. `unknown`: the boot
    or the process table cannot be read, or the pid now names another process. Unknown is never read as gone.
    """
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
