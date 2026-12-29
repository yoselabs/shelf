from __future__ import annotations

import tomllib
from fnmatch import fnmatch
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence
    from pathlib import Path

__all__ = ["REPO_WIDE", "ROOT", "member_folder", "member_invocation", "scope_steps"]

ROOT = "root"
REPO_WIDE = "repo"


def member_invocation(repo: Path, invoked_from: Path | None) -> bool:
    if invoked_from is None:
        return False
    root = repo.resolve()
    here = invoked_from.resolve()
    if not here.is_relative_to(root):
        return False
    ancestors = [path for path in (here, *here.parents) if path.is_relative_to(root)]
    return any(member_folder(folder, here) is not None for folder in ancestors)


def member_folder(folder: Path, invoked_from: Path) -> str | None:
    root = folder.resolve()
    here = invoked_from.resolve()
    manifest = root / "pyproject.toml"
    if not here.is_relative_to(root) or not manifest.is_file():
        return None
    workspace = tomllib.loads(manifest.read_text(encoding="utf-8")).get("tool", {}).get("uv", {}).get("workspace", {})
    holding = [
        member.resolve()
        for pattern in workspace.get("members", [])
        for member in sorted(root.glob(pattern))
        if member != root
        and (member / "pyproject.toml").is_file()
        and not any(fnmatch(member.relative_to(root).as_posix(), pattern) for pattern in workspace.get("exclude", []))
        and here.is_relative_to(member.resolve())
        and member.resolve().is_relative_to(root)
    ]
    return max(holding, key=lambda path: len(path.parts)).relative_to(root).as_posix() if holding else None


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
