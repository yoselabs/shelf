from __future__ import annotations

import subprocess
import sys
from pathlib import Path
from typing import TYPE_CHECKING

from any_sandbox.bwrap import BWRAP_PLACES, ISOLATION
from any_sandbox.refusal import UnenforceableError

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

SANDBOX_EXEC = "/usr/bin/sandbox-exec"

type Runner = Callable[..., subprocess.CompletedProcess[str]]


def _probe(system: str, places: Sequence[str]) -> list[str]:
    if system == "darwin":
        return [SANDBOX_EXEC, "-p", "(version 1)(allow default)", "/usr/bin/true"]
    if system != "linux":
        reason = f"no sandbox for {system}: only macOS (sandbox-exec) and Linux (bwrap) are supported"
        raise UnenforceableError(reason)
    tool = next((x for x in places if Path(x).is_file()), None)
    if tool is None:
        reason = f"bwrap is not installed (looked at {', '.join(places)}): install bubblewrap, Linux has no box without it"
        raise UnenforceableError(reason)
    return [tool, *ISOLATION, "--", tool, "--version"]


def enforcer(*, platform: str = "", runner: Runner = subprocess.run, places: Sequence[str] = BWRAP_PLACES) -> str:
    probe = _probe(platform or sys.platform, places)
    name = Path(probe[0]).name
    try:
        r = runner(probe, capture_output=True, text=True, timeout=20, check=False)
    except (OSError, subprocess.SubprocessError) as e:
        reason = f"{name} could not run: {e}"
        raise UnenforceableError(reason) from e
    if r.returncode != 0:
        reason = f"{name} exited {r.returncode}: {(r.stderr or '').strip()[:300]}"
        raise UnenforceableError(reason)
    return probe[0]


def check(*, platform: str = "", runner: Runner = subprocess.run, places: Sequence[str] = BWRAP_PLACES) -> str | None:
    try:
        enforcer(platform=platform, runner=runner, places=places)
    except UnenforceableError as e:
        return e.reason
    return None


def require(*, platform: str = "", runner: Runner = subprocess.run, places: Sequence[str] = BWRAP_PLACES) -> None:
    enforcer(platform=platform, runner=runner, places=places)
