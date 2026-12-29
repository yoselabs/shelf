from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal

from stream_proc import StreamProcError
from stream_proc import run as run_process

from gate_runner.errors import GateError

if TYPE_CHECKING:
    import threading
    from collections.abc import Callable, Mapping, Sequence
    from pathlib import Path

__all__ = ["RUNNER_IDLE_S", "RUNNER_STALL_S", "CappedError", "CappedResult", "RunResult", "run_capped_tree", "run_runner"]

RUNNER_IDLE_S = 1500.0
RUNNER_STALL_S = 300.0


@dataclass(frozen=True)
class RunResult:
    returncode: int | None
    stopped: Literal["wall", "idle", "stall", "stopped", "rss"] | None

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
    stall: float = RUNNER_STALL_S,
    on_output: Callable[[str], None] | None = None,
    env: Mapping[str, str] | None = None,
    stop: threading.Event | None = None,
) -> RunResult:
    result = run_process(
        [*runner, *units],
        cwd=cwd,
        env=env,
        on_stdout=on_output,
        on_stderr=on_output,
        timeout=wall,
        idle=idle,
        stall=stall or None,
        stop=stop,
    )
    return RunResult(result.returncode, result.timed_out)


class CappedError(GateError):
    pass


@dataclass(frozen=True)
class CappedResult:
    returncode: int | None
    over_cap: bool
    secs: float


def run_capped_tree(cmd: Sequence[str], *, max_rss: int, out: Callable[[str], None], err: Callable[[str], None]) -> CappedResult:
    try:
        result = run_process(cmd, on_stdout=out, on_stderr=err, max_rss=max_rss)
    except StreamProcError as error:
        raise CappedError(str(error)) from error
    return CappedResult(result.returncode, result.timed_out == "rss", result.secs)
