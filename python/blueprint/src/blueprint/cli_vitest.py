from __future__ import annotations

import os
import sys
from typing import TYPE_CHECKING

import stream_proc
from gate_runner.pool_claims import cpu_activity, reserve_jobs

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping
    from pathlib import Path

TIMEOUT = 1800.0


def spawn(cmd: list[str], cwd: Path, *, env: Mapping[str, str] | None = None, activity: Callable[[Path], float] = cpu_activity) -> int:
    with reserve_jobs(8, os.environ if env is None else env, _pool_notice, activity=activity) as pool:
        bounded = [*cmd, f"--maxWorkers={pool.workers}"]
        return stream_proc.completed(bounded, cwd=cwd, env=pool.env, check=False, timeout=TIMEOUT).returncode


def _pool_notice(message: str) -> None:
    sys.stderr.write(f"blueprint: {message}\n")
