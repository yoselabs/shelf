from __future__ import annotations

import os
import signal
import subprocess
from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence
    from pathlib import Path


@dataclass(frozen=True)
class RunResult:
    exit: int | None
    stdout: str
    stderr: str
    timed_out: bool = False


class Runner(Protocol):
    def run(self, argv: Sequence[str], cwd: Path, env: Mapping[str, str], timeout: float) -> RunResult: ...


class SubprocessRunner:
    def run(self, argv: Sequence[str], cwd: Path, env: Mapping[str, str], timeout: float) -> RunResult:
        try:
            child = subprocess.Popen(
                list(argv),
                cwd=cwd,
                env=dict(env),
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                errors="replace",
                start_new_session=True,
            )
        except OSError as error:
            return RunResult(None, "", f"could not start {argv[0]}: {error}")
        try:
            out, err = child.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            os.killpg(child.pid, signal.SIGKILL)
            out, err = child.communicate()
            return RunResult(None, out or "", err or "", timed_out=True)
        return RunResult(child.returncode, out, err)
