from __future__ import annotations

import shlex
import shutil
from pathlib import Path
from typing import TYPE_CHECKING

from blueprint.config import SettingsConfig
from blueprint.testing import Repo

from blueprint import init

if TYPE_CHECKING:
    from collections.abc import Mapping


def apply_plan(root: Path, env: Mapping[str, str], *, hooks: bool, beads: bool, taken: frozenset[str] = frozenset()) -> int:
    bin_dir = root.parent / "install-bin"
    bin_dir.mkdir(exist_ok=True)
    tools = Repo(root, bin_dir)
    for tool in ("uv", "pnpm", "npm", "mise"):
        executable = shutil.which(tool, path=env.get("PATH", ""))
        forward = f'exec {shlex.quote(executable)} "$@"' if executable else "exit 1"
        local = bool(executable and Path(executable).resolve().is_relative_to(root.parent.resolve()))
        install = forward if local else "exit 0"
        tools.write_executable(
            f"../install-bin/{tool}",
            "#!/bin/sh\n"
            + ('if [ "$1" = lock ] && [ ! -e uv.lock ]; then echo "version = 1" > uv.lock; fi\n' if tool == "uv" else "")
            + f'case "$1" in lock|sync|install) {install};; esac\n{forward}\n',
        )
    asked = {**env, "PATH": f"{bin_dir}:{env.get('PATH', '')}"}
    done = init.write_plan(root, asked, taken, SettingsConfig(beads=beads, no_hooks=not hooks))
    return done if isinstance(done, int) else 0
