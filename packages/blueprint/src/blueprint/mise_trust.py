"""An untrusted mise config in the repo, said once and actionably.

Until the owner trusts the config every mise shim (uv, just, bd) refuses with raw mise errors. Blueprint never trusts it: the config
can run code, so trusting is the owner's yes. The same diagnosis `.config/blueprint/workspace-init` prints.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from blueprint.model import Context, walk_cache
from blueprint.profile import detect, load_state
from blueprint.tools import mise as mise_tool

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path

EXIT = 3  # the workspace-init script's exit for the same condition


def diagnosis(repo: Path, env: Mapping[str, str]) -> str | None:
    """One line naming the untrusted mise config of `repo` and the command that trusts it; None when trusted or no mise."""
    if not any((repo / name).is_file() for name in (mise_tool.CONFIG, f".config/{mise_tool.CONFIG}")):
        return None
    with walk_cache():  # detection asks the tree dozens of questions: list it once, not once per question
        ctx = Context(repo=repo, profile=detect(repo, load_state(repo)), env=dict(env))
    shown = ctx.run_fresh("mise", "trust", "--show", timeout=30)
    if shown is None:
        return None  # no mise on PATH, or it did not answer: nothing to diagnose
    home = ctx.env.get("HOME", "")
    for line in shown.stdout.splitlines():
        path, _, verdict = line.rpartition(":")
        shown_path = path.strip()
        if verdict.strip() != "untrusted":
            continue
        if home and shown_path.startswith("~"):  # mise abbreviates the home folder
            shown_path = home + shown_path[1:]
        if shown_path == str(repo) or shown_path.startswith(f"{repo}/"):
            # `mise trust --show` names the folder, not the file; the command that trusts is the one naming the config file.
            configs = [str(repo / name) for name in (f".config/{mise_tool.CONFIG}", mise_tool.CONFIG) if (repo / name).is_file()]
            named = "; ".join(f"mise trust --yes {config}" for config in configs)
            return (
                f"mise config {', '.join(configs)} is untrusted, so every mise shim (uv, just, bd) refuses here; read it, then run: {named}"
            )
    return None
