from __future__ import annotations

import json
import os
import shlex
import subprocess
import sys
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence
    from pathlib import Path


def _starter_command(argv: list[str], repo: Path, env: Mapping[str, str]) -> subprocess.CompletedProcess[str]:
    sys.stdout.write(f"starter trial: {shlex.join(argv)}\n")
    sys.stdout.flush()
    done = subprocess.run(argv, cwd=repo, env=dict(env), capture_output=True, text=True, check=False, timeout=900)
    if done.returncode:
        sys.stderr.write(done.stdout)
        sys.stderr.write(done.stderr)
    return done


def run(repo: Path, engine: Sequence[str], env: Mapping[str, str]) -> None:
    initialize = ["uv", "init", "--package", "--name", "blueprint-starter", "--vcs", "none", "--no-workspace", "--author-from", "none"]
    _trial(repo, engine, env, initialize, ["uv", "run", "just", "check"])


def node(repo: Path, engine: Sequence[str], env: Mapping[str, str]) -> None:
    _trial(repo, engine, env, ["npm", "init", "-y"], ["just", "check"])


def _trial(repo: Path, engine: Sequence[str], env: Mapping[str, str], initialize: list[str], check: list[str]) -> None:
    repo.mkdir()
    trusted = {**env, "MISE_TRUSTED_CONFIG_PATHS": os.pathsep.join(filter(None, (env.get("MISE_TRUSTED_CONFIG_PATHS"), str(repo))))}
    commands = [
        ["git", "init"],
        initialize,
    ]
    for argv in commands:
        _starter_command(argv, repo, trusted).check_returncode()
    planned = _starter_command([*engine, "--json"], repo, trusted)
    if planned.returncode not in {0, 1, 2}:
        planned.check_returncode()
    digest = json.loads(planned.stdout)["digest"]
    _starter_command([*engine, "apply", "--approve", digest], repo, trusted).check_returncode()
    _starter_command(check, repo, trusted).check_returncode()
