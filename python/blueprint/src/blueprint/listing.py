from __future__ import annotations

import subprocess
from typing import TYPE_CHECKING

from blueprint.model_walk import FileListing, listed_once

if TYPE_CHECKING:
    from pathlib import Path

LS_FILES = ("ls-files", "-s", "-t", "-z", "--cached", "--others", "--exclude-standard")
__all__ = ["FileListing"]
_UNTRACKED = "?"


def parse(output: str) -> FileListing:
    tracked: list[str] = []
    untracked: list[str] = []
    modes: dict[str, str] = {}
    blobs: dict[str, str] = {}
    for entry in filter(None, output.split("\0")):
        tag, _, rest = entry.partition(" ")
        if tag == _UNTRACKED:
            untracked.append(rest)
            continue
        fields, _, path = rest.partition("\t")
        if path not in modes:
            tracked.append(path)
            modes[path], blobs[path] = fields.split(" ")[:2]
    return FileListing(tuple(tracked), tuple(untracked), modes, blobs)


def under(paths: tuple[str, ...], folder: str) -> list[str]:
    return [p for p in paths if p == folder or p.startswith(f"{folder}/")]


def read(repo: Path) -> FileListing | None:
    done = subprocess.run(
        ["git", *LS_FILES],
        cwd=repo,
        capture_output=True,
        text=True,
        errors="surrogateescape",
        check=False,
        timeout=60.0,
    )
    return parse(done.stdout) if done.returncode == 0 else None


def tracked_python(repo: Path) -> list[str]:
    found = listed_once(repo, lambda: read(repo))
    if found is None:
        return []
    return sorted(p for p in found.visible if p.endswith(".py") and (repo / p).is_file())
