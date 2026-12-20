"""`blueprint apply` as one transaction: a failed write stage puts back every file the stages before it wrote (shelf-nbmm.161).

Git is the base: a file clean against HEAD comes back with `git restore`; the files that were already dirty or untracked when apply
began are held as bytes and written back; a file apply created is deleted. What no file holds (an installed environment, an ignored
path) stays as it is.
"""

from __future__ import annotations

import stat
import subprocess
import sys
from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pathlib import Path

_TIMEOUT = 120
_UNTRACKED = "??"
_ENTRY_PREFIX = 3  # "XY " before the path in `git status --porcelain -z`


@dataclass(frozen=True)
class _Held:
    """One file as it was: its bytes and permission bits, or None when it was absent."""

    data: bytes | None
    mode: int


def _txn_entries(repo: Path) -> dict[str, str] | None:
    """Path -> two-letter status of every file that differs from HEAD or is untracked and not ignored; None outside a git repo."""
    done = subprocess.run(
        ["git", "status", "--porcelain", "-z", "--untracked-files=all", "--no-renames"],
        cwd=repo,
        capture_output=True,
        check=False,
        timeout=_TIMEOUT,
    )
    if done.returncode != 0:
        return None
    entries = (item.decode("utf-8", errors="surrogateescape") for item in done.stdout.split(b"\0") if item)
    return {entry[_ENTRY_PREFIX:]: entry[:2] for entry in entries}


def changed_files(repo: Path) -> dict[str, str] | None:
    """Path -> two-letter git status of every file that differs from HEAD or is untracked; None outside a git repo."""
    return _txn_entries(repo)


def _txn_hold(repo: Path, name: str) -> _Held | None:
    """The file as it is; None for a link or a folder, which apply never writes and rollback never touches."""
    path = repo / name
    if path.is_symlink() or path.is_dir():
        return None
    if not path.exists():
        return _Held(None, 0)
    return _Held(path.read_bytes(), stat.S_IMODE(path.stat().st_mode))


def _txn_put_back(repo: Path, name: str, held: _Held) -> None:
    path = repo / name
    if held.data is None:
        path.unlink(missing_ok=True)
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(held.data)
    path.chmod(held.mode)


def _txn_prune(repo: Path, name: str) -> None:
    """Remove the folders a deleted file leaves empty, up to the repo."""
    parent = (repo / name).parent
    while parent != repo:
        try:
            parent.rmdir()
        except OSError:
            return
        parent = parent.parent


def _txn_restore(repo: Path, held: dict[str, _Held]) -> None:
    now = _txn_entries(repo) or {}
    committed = sorted(name for name, code in now.items() if name not in held and code != _UNTRACKED)
    for name, code in sorted(now.items()):
        if name not in held and code == _UNTRACKED:  # apply made it
            (repo / name).unlink(missing_ok=True)
            _txn_prune(repo, name)
    if committed:
        subprocess.run(
            ["git", "restore", "--source=HEAD", "--staged", "--worktree", "--", *committed],
            cwd=repo,
            capture_output=True,
            check=False,
            timeout=_TIMEOUT,
        )
    for name, was in sorted(held.items()):
        _txn_put_back(repo, name, was)
        if was.data is None:
            _txn_prune(repo, name)


@dataclass(frozen=True)
class Transaction:
    """The repo as `begin` found it; `restore` puts it back. Outside a git repo there is no base to restore from: nothing is held and
    `restore` does nothing."""

    repo: Path
    held: dict[str, _Held]

    @classmethod
    def begin(cls, repo: Path) -> Transaction:
        entries = _txn_entries(repo)
        held = {} if entries is None else {name: file for name in entries if (file := _txn_hold(repo, name)) is not None}
        return cls(repo, held if entries is not None else {})

    def restore(self) -> None:
        if _txn_entries(self.repo) is None:
            return
        _txn_restore(self.repo, self.held)
        sys.stderr.write("apply: failed; every file is back as it was before apply (an installed environment is not)\n")
