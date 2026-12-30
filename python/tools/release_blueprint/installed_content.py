from __future__ import annotations

import json
import subprocess
import tomllib
from pathlib import PurePosixPath
from typing import TYPE_CHECKING

from tools.release_blueprint import release_records
from tools.workspace import revision_members, revision_workspace

if TYPE_CHECKING:
    from pathlib import Path

_WORKSPACE_DEPTH = 2


def _content(repo: Path, rev: str) -> dict[str, object]:
    files: dict[str, tuple[str, str]] = {}
    for entry in release_records.git(repo, "ls-tree", "-r", "-z", rev).split("\0"):
        if entry:
            metadata, path = entry.split("\t", 1)
            mode, _, blob = metadata.split()
            files[path] = mode, blob
    workspace = revision_workspace(repo, rev, release_records.git)
    members = revision_members(repo, rev, release_records.git)
    if not members:
        msg = "cannot read workspace members"
        raise ValueError(msg)
    trees: set[PurePosixPath] = {workspace / "tools" / name for name in ("consumer_replay", "release_blueprint", "workspace", "changelog")}
    for path in files:
        name = PurePosixPath(path)
        if len(name.parts) <= _WORKSPACE_DEPTH and (
            name.name == "pnpm-workspace.yaml"
            or (name.name == "package.json" and "workspaces" in json.loads(release_records.git(repo, "show", f"{rev}:{path}")))
        ):
            trees.add(name.parent)
    inputs = {str(workspace / name) for name in ("uv.lock", ".python-version", "uv.toml")}
    content: dict[str, object] = {}
    for path, entry in files.items():
        member = any(
            path.startswith(f"{directory}/")
            and not path.startswith(f"{directory}/tests/")
            and not (str(PurePosixPath(path).parent) == f"{directory}/changes" and path.endswith(".md"))
            and path != f"{directory}/CHANGELOG.md"
            for directory in members.values()
        )
        if (
            member
            or path in inputs
            or path.startswith(".config/consumer-replay/")
            or any(PurePosixPath(path).is_relative_to(root) for root in trees)
        ):
            content[path] = entry
    manifest = str(workspace / "pyproject.toml")
    data = tomllib.loads(release_records.git(repo, "show", f"{rev}:{manifest}"))
    content[manifest] = files[manifest][0], data.get("project"), data.get("build-system"), data.get("tool", {}).get("uv")
    return content


def reason(repo: Path, before: str, after: str) -> str | None:
    try:
        old, new = _content(repo, before), _content(repo, after)
        changed = next((path for path in sorted(old.keys() | new.keys()) if old.get(path) != new.get(path)), None)
    except (OSError, subprocess.SubprocessError, ValueError, TypeError, KeyError, AttributeError) as error:
        return f"cannot prove identical installed content: {error}"
    return f"{changed}: installed content or trial configuration differs" if changed else None
