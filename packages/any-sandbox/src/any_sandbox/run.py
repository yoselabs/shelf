from __future__ import annotations

import subprocess
from typing import TYPE_CHECKING

from child_env import build_env

from any_sandbox.probe import SANDBOX_EXEC, require
from any_sandbox.sbpl import profile

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence
    from pathlib import Path

    from any_sandbox.box import Box


def child_env(box: Box, parent_env: Mapping[str, str]) -> dict[str, str]:
    return build_env(parent_env, allow=box.env_allow, extra=box.env_extra)


def wrap(box: Box, command: Sequence[str]) -> list[str]:
    require()
    return [SANDBOX_EXEC, "-p", profile(box), *command]


def run(
    box: Box, command: Sequence[str], *, parent_env: Mapping[str, str], cwd: Path | None = None, timeout: float | None = None
) -> subprocess.CompletedProcess[str]:
    argv = wrap(box, command)
    return subprocess.run(argv, env=child_env(box, parent_env), cwd=cwd, capture_output=True, text=True, timeout=timeout, check=False)
