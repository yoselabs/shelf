from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from child_env import NotFound, find

from git_porcelain.errors import GitError
from git_porcelain.history import _remote
from git_porcelain.porcelain import git_env, git_returncode, run_git, try_git

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping

    from git_porcelain.api import CommandResult

_FILTER = {
    "filter.lfs.process": "git-lfs filter-process",
    "filter.lfs.clean": "git-lfs clean -- %f",
    "filter.lfs.smudge": "git-lfs smudge -- %f",
    "filter.lfs.required": "true",
}


def lfs_available(*, ambient: Mapping[str, str]) -> bool:
    env = git_env(ambient)
    try:
        find("git", env)
        find("git-lfs", env)
    except NotFound:
        return False
    try:
        return git_returncode(Path.cwd(), "lfs", "version", ambient=ambient) == 0
    except GitError:
        return False


def lfs_setup(repo: Path, *, ambient: Mapping[str, str]) -> bool:
    if not lfs_available(ambient=ambient):
        return False
    for key, value in _FILTER.items():
        current = try_git(repo, "config", "--local", "--get", key, ambient=ambient).strip()
        if current != value:
            run_git(repo, "config", "--local", key, value, ambient=ambient)
    return True


def lfs_checkout(repo: Path, *, ambient: Mapping[str, str]) -> None:
    if git_returncode(repo, "rev-parse", "--verify", "-q", "HEAD", ambient=ambient) == 0:
        run_git(repo, "lfs", "checkout", ambient=ambient)


def lfs_paths(repo: Path, paths: Iterable[str], *, ambient: Mapping[str, str]) -> set[str]:
    wanted = list(dict.fromkeys(paths))
    if not wanted:
        return set()
    out = run_git(repo, "check-attr", "-z", "filter", "--", *wanted, ambient=ambient)
    fields = out.split("\0")
    owned: set[str] = set()
    for i in range(0, len(fields) - 2, 3):
        path, _attr, value = fields[i : i + 3]
        if value == "lfs":
            owned.add(path)
    return owned


def lfs_push(
    repo: Path, remote: str, ref: str, *, ambient: Mapping[str, str], timeout: float = 600, config: Mapping[str, str] | None = None
) -> CommandResult:
    return _remote(repo, "lfs", "push", remote, ref, timeout=timeout, config=config, ambient=ambient)


def lfs_fetch(
    repo: Path, remote: str, ref: str, *, ambient: Mapping[str, str], timeout: float = 600, config: Mapping[str, str] | None = None
) -> CommandResult:
    return _remote(repo, "lfs", "fetch", remote, ref, timeout=timeout, config=config, ambient=ambient)
