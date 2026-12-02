"""The git adapter: which files the default branch holds."""

from __future__ import annotations

import subprocess
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pathlib import Path

TIMEOUT_SECONDS = 60
DEFAULT_BRANCHES = ("main", "master")


def tracked_files(root: Path) -> frozenset[str]:
    """Repo-relative paths committed on the default branch of the checkout at ``root``; empty when there is none.

    A file only in the working tree, or only on another branch, is not in the set.
    """
    for branch in DEFAULT_BRANCHES:
        done = subprocess.run(
            ["git", "ls-tree", "-r", "--name-only", branch], cwd=root, capture_output=True, text=True, check=False, timeout=TIMEOUT_SECONDS
        )
        if done.returncode == 0:
            return frozenset(done.stdout.splitlines())
    return frozenset()
