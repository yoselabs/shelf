from __future__ import annotations

import subprocess
from typing import TYPE_CHECKING

from any_sandbox.bwrap import bwrap_args
from any_sandbox.probe import SANDBOX_EXEC, enforcer
from any_sandbox.sbpl import profile

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence
    from pathlib import Path

    from any_sandbox.box import Box


def wrap(box: Box, command: Sequence[str]) -> list[str]:
    tool = enforcer()
    if tool == SANDBOX_EXEC:
        return [tool, "-p", profile(box), *command]
    return [tool, *bwrap_args(box), "--", *command]


def run(
    box: Box, command: Sequence[str], *, env: Mapping[str, str], cwd: Path | None = None, timeout: float | None = None
) -> subprocess.CompletedProcess[str]:
    argv = wrap(box, command)
    return subprocess.run(argv, env=env, cwd=cwd, capture_output=True, text=True, timeout=timeout, check=False)
