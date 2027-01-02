from __future__ import annotations

import os
import shlex
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from blueprint.stacks.node.settings import NodeSettings


def architecture_command(repo: Path, folder: Path, settings: NodeSettings) -> str:
    config = settings.configs.get("architecture")
    if config is None:
        return ""
    members = any((path.parent / "package.json").is_file() for path in sorted(folder.glob("*/src")))
    target = "src" if (folder / "src").is_dir() else "./*/src" if members else "./*.js"
    if config.origin == "local":
        return f"pnpm exec depcruise {target} --config {shlex.quote(Path(config.path).name)}"
    relative = os.path.relpath(repo / config.base, folder)
    source = os.path.relpath(folder / target, repo / config.base)
    return f"cd {shlex.quote(relative)} && pnpm exec depcruise {shlex.quote(source)} --config {shlex.quote(Path(config.path).name)}"


def unused_command(repo: Path, folder: Path, settings: NodeSettings) -> str:
    config = settings.configs.get("unused code")
    if config is None:
        return ""
    if config.origin == "local":
        return "pnpm exec knip"
    workspace = repo / config.base
    command = f"cd {shlex.quote(os.path.relpath(workspace, folder))} && pnpm exec knip"
    return f"{command} --workspace {shlex.quote(os.path.relpath(folder, workspace))}"
