"""Run a stack's test runner on the units a plan left, under a wall and an idle limit.

The core does not know what a unit is or how its tests run. A runner is any command that takes the units as its last arguments and exits 0
when they are green (the Python adapter's is `python -m gate_runner_python run`, a .NET one would wrap `dotnet test`). A limit
stops the whole
process tree (stream-proc), so a hung test cannot hold the box.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal

from stream_proc import StreamProcError
from stream_proc import run as run_process

from gate_runner.errors import GateError

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping, Sequence
    from pathlib import Path

__all__ = ["CappedError", "CappedResult", "RunResult", "run_capped_tree", "run_runner"]


@dataclass(frozen=True)
class RunResult:
    """The runner's exit code (None when we stopped it), and why we stopped it (`wall`, `idle` or `stopped`), if we did."""

    returncode: int | None
    stopped: Literal["wall", "idle", "stopped", "rss"] | None

    @property
    def ok(self) -> bool:
        return self.stopped is None and self.returncode == 0


def run_runner(
    runner: Sequence[str],
    units: Sequence[str],
    *,
    cwd: Path,
    wall: float,
    idle: float,
    on_output: Callable[[str], None] | None = None,
    env: Mapping[str, str] | None = None,
) -> RunResult:
    """Run `runner UNIT...` in `cwd` with `env` (None: ours); its output lines (newline kept) go to `on_output`."""
    result = run_process([*runner, *units], cwd=cwd, env=env, on_stdout=on_output, on_stderr=on_output, timeout=wall, idle=idle)
    return RunResult(result.returncode, result.timed_out)


class CappedError(GateError):
    """A resident-set cap cannot be enforced here (the host has no process table)."""


@dataclass(frozen=True)
class CappedResult:
    """How a capped command ended: its exit code (None when a signal ended it), whether the cap stopped it, and the seconds it ran."""

    returncode: int | None
    over_cap: bool
    secs: float


def run_capped_tree(cmd: Sequence[str], *, max_rss: int, out: Callable[[str], None], err: Callable[[str], None]) -> CappedResult:
    """Run `cmd`, stopping it and all under it when their resident set passes `max_rss` bytes (stream-proc's process table)."""
    try:
        result = run_process(cmd, on_stdout=out, on_stderr=err, max_rss=max_rss)
    except StreamProcError as error:
        raise CappedError(str(error)) from error
    return CappedResult(result.returncode, result.timed_out == "rss", result.secs)
