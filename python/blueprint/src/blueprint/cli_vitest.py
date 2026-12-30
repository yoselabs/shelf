from __future__ import annotations

import os
import subprocess
import sys
from typing import TYPE_CHECKING

from gate_runner.pool_claims import reserve_jobs

if TYPE_CHECKING:
    from pathlib import Path

TIMEOUT = 1800.0


def spawn(cmd: list[str], cwd: Path) -> int:
    with reserve_jobs(8, os.environ, _pool_notice) as pool:
        bounded = [*cmd, f"--maxWorkers={pool.workers}"]
        return subprocess.run(bounded, cwd=cwd, env=pool.env, check=False, timeout=TIMEOUT).returncode


def _pool_notice(message: str) -> None:
    sys.stderr.write(f"blueprint: {message}\n")
