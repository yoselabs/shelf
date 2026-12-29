from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence
    from pathlib import Path

__all__ = ["REPO_WIDE", "ROOT", "scope_steps"]

ROOT = "root"
REPO_WIDE = "repo"


def scope_steps(names: Sequence[str], labels: Mapping[str, str], repo: Path, invoked_from: Path) -> tuple[list[str], str | None]:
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
