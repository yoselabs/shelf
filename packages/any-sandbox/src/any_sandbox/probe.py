from __future__ import annotations

import subprocess
import sys
from typing import TYPE_CHECKING

from any_sandbox.refusal import UnenforceableError

if TYPE_CHECKING:
    from collections.abc import Callable

SANDBOX_EXEC = "/usr/bin/sandbox-exec"
PROBE = [SANDBOX_EXEC, "-p", "(version 1)(allow default)", "/usr/bin/true"]

type Runner = Callable[..., subprocess.CompletedProcess[str]]


def check(*, platform: str = "", runner: Runner = subprocess.run) -> str | None:
    system = platform or sys.platform
    if system != "darwin":
        return f"no sandbox for {system}: only macOS (sandbox-exec) is supported"
    try:
        r = runner(PROBE, capture_output=True, text=True, timeout=20, check=False)
    except (OSError, subprocess.SubprocessError) as e:
        return f"sandbox-exec could not run: {e}"
    if r.returncode != 0:
        return f"sandbox-exec exited {r.returncode}: {(r.stderr or '').strip()[:160]}"
    return None


def require(*, platform: str = "", runner: Runner = subprocess.run) -> None:
    if reason := check(platform=platform, runner=runner):
        raise UnenforceableError(reason)
