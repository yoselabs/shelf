from __future__ import annotations

import shlex
from typing import TYPE_CHECKING

import child_env

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path


def write(bin_dir: Path, env: Mapping[str, str]) -> None:
    for tool in ("uv", "pnpm", "npm"):
        try:
            executable = child_env.find(tool, env).path
        except child_env.NotFound:
            forward = "exit 127"
        else:
            forward = f'exec {shlex.quote(str(executable))} "$@"'
        path = bin_dir / tool
        path.write_text(
            '#!/bin/sh\nfor arg in "$@"; do\n'
            'case "$arg" in install|i|ci|add|lock|sync) exit 0;; esac\ndone\n'
            f"export UV_NO_SYNC=1 UV_OFFLINE=1 UV_PYTHON_DOWNLOADS=never\n{forward}\n",
            encoding="utf-8",
        )
        path.chmod(0o755)
