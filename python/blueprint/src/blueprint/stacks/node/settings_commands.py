from __future__ import annotations

import os
import shlex
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pathlib import Path

    from blueprint.stacks.node.settings import NodeSettings


def _node_job_command(repo: Path, folder: Path, job: str, runner: str) -> str:
    root = shlex.quote(os.path.relpath(repo, folder))
    return f"{runner} python -I -m blueprint gate folder-{job} --repo {root}"


def architecture_command(repo: Path, folder: Path, settings: NodeSettings, runner: str) -> str:
    return _node_job_command(repo, folder, "arch", runner) if "architecture" in settings else ""


def unused_command(repo: Path, folder: Path, settings: NodeSettings, runner: str) -> str:
    return _node_job_command(repo, folder, "deps", runner) if "unused code" in settings else ""
