from __future__ import annotations

import fnmatch
import os
from pathlib import Path
from typing import TYPE_CHECKING

from stream_proc import capture

if TYPE_CHECKING:
    from collections.abc import Sequence

_SKIP_DIRS = {".git", ".claude", ".venv", "node_modules", "__pycache__"}
SKIPPED_PREFIX = "skipped "
GIT_TIMEOUT = 600.0


def _git(repo: Path, *args: str) -> list[str] | None:
    done = capture(["git", *args], cwd=repo, timeout=GIT_TIMEOUT)
    return done.text.split("\0") if done.exit == 0 else None


DEFAULT_BRANCHES = tuple(f"refs/remotes/origin/{name}" for name in ("HEAD", "main", "master"))


def _commit(repo: Path, *args: str) -> str | None:
    found = _git(repo, *args)
    return found[0].strip() if found and found[0].strip() else None


def base(repo: Path) -> str | None:
    listed = _commit(repo, "for-each-ref", "--format=%(refname)", *DEFAULT_BRANCHES)
    if listed is None:
        return _commit(repo, "merge-base", "HEAD", "@{upstream}")
    default = listed.splitlines()[0]
    return _commit(repo, "merge-base", "--octopus", "HEAD", "@{upstream}", default) or _commit(repo, "merge-base", "HEAD", default)


def everything(repo: Path) -> list[str]:
    listed = _git(repo, "ls-files", "-z", "--cached", "--others", "--exclude-standard")
    if listed is not None:
        return sorted(p for p in set(listed) if p)
    walked: list[str] = []
    for root, dirs, names in os.walk(repo):
        dirs[:] = [d for d in dirs if d not in _SKIP_DIRS]
        walked += [(Path(root) / n).relative_to(repo).as_posix() for n in names]
    return sorted(walked)


def changed(repo: Path) -> list[str] | None:
    start = base(repo)
    return None if start is None else changed_since(repo, start)


def changed_since(repo: Path, start: str) -> list[str] | None:
    tracked = _git(repo, "diff", "-z", "--name-only", "--no-renames", start)
    untracked = _git(repo, "ls-files", "-z", "--others", "--exclude-standard")
    if tracked is None or untracked is None:
        return None
    return sorted({p for p in (*tracked, *untracked) if p})


def select(repo: Path, patterns: list[str], configs: Sequence[str] = (), *, skip: Sequence[str] = (), scope: str = "changed") -> list[str]:
    moved = changed(repo) if scope != "all" else None
    config_moved = moved is not None and any(fnmatch.filter(moved, c) for c in configs)
    pool = everything(repo) if moved is None or config_moved else moved

    def wanted(path: str) -> bool:
        return (
            (repo / path).is_file()
            and any(fnmatch.fnmatchcase(path, g) for g in patterns)
            and not any(fnmatch.fnmatchcase(path, g) for g in skip)
        )

    return [p for p in pool if wanted(p)]
