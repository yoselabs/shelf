"""One linked worktree as git lists it, with its ``.git`` pointer verified: ``Worktree.inspect()``.

A driver that hands a worktree to an untrusted author must not follow a pointer the author can redirect. ``pointer`` therefore judges
``<worktree>/.git`` with the resolution git itself uses and accepts only the layout ``git worktree add`` writes: the worktree path has no
symlink in it; ``.git`` is a regular ``gitdir:`` file; the git directory G it names resolves, with no symlink on the way, to a folder
directly under ``<C>/worktrees`` outside the worktree; C (from ``G/commondir``) is also outside it; and ``G/gitdir`` points back at
exactly ``<worktree>/.git``. Plain reads only: a folder, symlink or FIFO at ``.git`` is refused before any open. A caller that wants
later git calls pinned to the verified G opens its ``RealRepo`` with ``pins={path: checkout.gitdir}``.
"""

from __future__ import annotations

import os
import re
import stat
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import TYPE_CHECKING, Final

if TYPE_CHECKING:
    from git_porcelain.api import Worktree
    from git_porcelain.api_results import Sha

__all__ = ["Checkout", "NotListed", "Pointer", "WorktreeProblem", "Redirected", "inspect", "pointer"]

_POINTER_CAP: Final = 4096  # bytes of a ``.git`` pointer, ``commondir`` or ``gitdir`` file
_GITDIR: Final = re.compile(r"gitdir:\s*(.+)")


class WorktreeProblem(StrEnum):
    UNBORN = "unborn"
    BRANCH = "branch"
    HEAD_MOVED = "head_moved"
    DIRTY = "dirty"


@dataclass(frozen=True)
class Pointer:
    """The linked git directory and the common git directory a worktree's ``.git`` names."""

    gitdir: Path
    common: Path


@dataclass(frozen=True)
class Checkout:
    """The worktree as git lists it, behind a verified pointer: ``head`` is None while it is unborn, ``branch`` None while detached."""

    head: Sha | None
    branch: str | None
    dirty: bool
    gitdir: Path

    def problem(self, branch: str, at: str | None = None) -> WorktreeProblem | None:
        """None when the worktree is born, on exactly ``branch``, clean and (given ``at``) at that commit; the first thing wrong else."""
        if self.head is None:
            return WorktreeProblem.UNBORN
        if self.branch != branch:
            return WorktreeProblem.BRANCH
        if at is not None and self.head != at:
            return WorktreeProblem.HEAD_MOVED
        return WorktreeProblem.DIRTY if self.dirty else None


@dataclass(frozen=True)
class Redirected:
    """The pointer is not the layout git writes, or names another repository than the one asked."""


@dataclass(frozen=True)
class NotListed:
    """The pointer is sound but git does not list the worktree."""


def _small(path: Path) -> str | None:
    """A regular file of at most ``_POINTER_CAP`` bytes as stripped UTF-8 text; None when it is anything else."""
    try:
        entry = os.lstat(path)
        if not stat.S_ISREG(entry.st_mode) or entry.st_size > _POINTER_CAP:
            return None
        return path.read_bytes().decode("utf-8").strip()
    except (OSError, UnicodeDecodeError):
        return None


def _plain(path: Path) -> Path | None:
    """``path`` resolved, when resolving moved it nowhere (no symlink on the way)."""
    resolved = path.resolve()
    return resolved if resolved == Path(os.path.normpath(path)) else None


def pointer(checkout: Path) -> Pointer | None:
    """What ``<checkout>/.git`` names, if it is exactly the layout described in the module; else None."""
    if checkout.resolve() != checkout:
        return None
    dotgit = checkout / ".git"
    text = _small(dotgit)
    found = None if text is None else _GITDIR.fullmatch(text)
    gitdir = None if found is None else _plain(checkout / found[1].strip())
    if gitdir is None or gitdir.is_relative_to(checkout) or not gitdir.is_dir() or gitdir.is_symlink():
        return None
    common = _small(gitdir / "commondir")
    shared = None if common is None else _plain(gitdir / common)
    if shared is None or shared.is_relative_to(checkout) or gitdir.parent != shared / "worktrees":
        return None
    back = _small(gitdir / "gitdir")
    return Pointer(gitdir, shared) if back is not None and (gitdir / back).resolve() == dotgit else None


def inspect(wt: Worktree, found: Pointer | None) -> Checkout | Redirected | NotListed:
    """``wt`` through ``found``, the verified pointer (None: redirected): the repository must be the one the pointer names, and git
    must list ``wt.path``. The dirty read is one status."""
    if found is None or wt.repo.identity().common_dir != found.common:
        return Redirected()
    info = next((each for each in wt.repo.worktrees() if each.path == wt.path), None)
    if info is None:
        return NotListed()
    return Checkout(info.head, info.branch, wt.dirty().raw, found.gitdir)
