from __future__ import annotations

import shlex
import subprocess
import sys
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping, Sequence
    from pathlib import Path

LIMIT = 300


def _announced(argv: Sequence[str], cwd: Path, launch: Callable[[], subprocess.CompletedProcess[str]]) -> subprocess.CompletedProcess[str]:
    command = shlex.join(argv)
    sys.stderr.write(f"starting: {command} in {cwd} (limit {LIMIT}s)\n")
    sys.stderr.flush()
    try:
        return launch()
    except subprocess.TimeoutExpired:
        sys.stderr.write(f"killed: {command} in {cwd} after {LIMIT}s\n")
        sys.stderr.flush()
        raise


def capture(argv: Sequence[str], *, cwd: Path, env: Mapping[str, str]) -> subprocess.CompletedProcess[str]:
    return _announced(
        argv,
        cwd,
        lambda: subprocess.run(argv, cwd=cwd, env=dict(env), capture_output=True, text=True, check=False, timeout=LIMIT),
    )


def attached(argv: Sequence[str], *, cwd: Path, env: Mapping[str, str]) -> subprocess.CompletedProcess[str]:
    return _announced(
        argv,
        cwd,
        lambda: subprocess.run(argv, cwd=cwd, env=dict(env), text=True, check=False, timeout=LIMIT),
    )
