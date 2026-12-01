"""A gate run from inside a project folder judges that project's steps only.

Steps carry labels `project:step` (`--label`); the project is the folder, `root` for the repo root and `repo` for a step that judges
the whole repo. From a folder a project holds, only that project's steps run; from the root, or from a folder no project holds, every
step does. The caller records that the run judged only part (`GateState.unjudged`), so no pass is recorded for the whole tree.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence
    from pathlib import Path

__all__ = ["REPO_WIDE", "ROOT", "scope_steps"]

ROOT = "root"
REPO_WIDE = "repo"


def scope_steps(names: Sequence[str], labels: Mapping[str, str], repo: Path, invoked_from: Path) -> tuple[list[str], str | None]:
    """`(steps to run, project)`: the steps of the deepest project folder holding `invoked_from`, or all of them and None."""
    try:
        inside = invoked_from.resolve().relative_to(repo.resolve()).as_posix()
    except ValueError:
        return list(names), None
    projects = {label.partition(":")[0] for label in labels.values() if ":" in label} - {ROOT, REPO_WIDE}
    holding = [p for p in projects if inside == p or inside.startswith(f"{p}/")]
    if not holding:
        return list(names), None
    project = max(holding, key=len)
    return [n for n in names if labels.get(n, "").partition(":")[0] == project], project
