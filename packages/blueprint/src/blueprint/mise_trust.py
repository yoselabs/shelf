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
    root = str(repo)
    for line in shown.stdout.splitlines():
        path, _, verdict = line.rpartition(":")
        if verdict.strip() == "untrusted" and root in path:
            return (
                f"mise config {path.strip()} is untrusted, so every mise shim (uv, just, bd) refuses here; "
                f"read it, then run: mise trust --yes {path.strip()}"
            )
    return None
