from __future__ import annotations

import os
from typing import TYPE_CHECKING

from blueprint.model import Context, walk_cache
from blueprint.profile import detect, load_state
from blueprint.tools import mise as mise_tool

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path

EXIT = 3
TRUSTED_PATHS = "MISE_TRUSTED_CONFIG_PATHS"


def for_copy(env: Mapping[str, str], repo: Path, copy: Path) -> dict[str, str]:
    if diagnosis(repo, env) is not None:
        return dict(env)
    held = [path for path in env.get(TRUSTED_PATHS, "").split(os.pathsep) if path]
    return {**env, TRUSTED_PATHS: os.pathsep.join((*held, str(copy.resolve())))}


def diagnosis(repo: Path, env: Mapping[str, str]) -> str | None:
    if not any((repo / name).is_file() for name in (mise_tool.CONFIG, f".config/{mise_tool.CONFIG}")):
        return None
    with walk_cache():
        ctx = Context(repo=repo, profile=detect(repo, load_state(repo)), env=dict(env))
    shown = ctx.run_fresh("mise", "trust", "--show", timeout=30)
    if shown is None:
        return None
    home = ctx.env.get("HOME", "")
    for line in shown.stdout.splitlines():
        path, _, verdict = line.rpartition(":")
        shown_path = path.strip()
        if verdict.strip() != "untrusted":
            continue
        if home and shown_path.startswith("~"):
            shown_path = home + shown_path[1:]
        if shown_path == str(repo) or shown_path.startswith(f"{repo}/"):
            configs = [str(repo / name) for name in (f".config/{mise_tool.CONFIG}", mise_tool.CONFIG) if (repo / name).is_file()]
            named = "; ".join(f"mise trust --yes {config}" for config in configs)
            return (
                f"mise config {', '.join(configs)} is untrusted, so every mise shim (uv, just, bd) refuses here; read it, then run: {named}"
            )
    return None
