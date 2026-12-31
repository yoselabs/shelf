from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol

from stream_proc import run

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence
    from pathlib import Path


@dataclass(frozen=True)
class RunResult:
    exit: int | None
    stdout: str
    stderr: str
    timed_out: bool = False


class CommandRunner(Protocol):
    def run(self, argv: Sequence[str], cwd: Path, env: Mapping[str, str], timeout: float) -> RunResult: ...


class StreamRunner:
    def run(self, argv: Sequence[str], cwd: Path, env: Mapping[str, str], timeout: float) -> RunResult:
        out: list[str] = []
        err: list[str] = []
        try:
            done = run(list(argv), cwd=cwd, env=dict(env), on_stdout=out.append, on_stderr=err.append, timeout=timeout)
        except OSError as error:
            return RunResult(None, "", f"could not start {argv[0]}: {error}")
        return RunResult(done.returncode, "".join(out), "".join(err), timed_out=done.timed_out is not None)
