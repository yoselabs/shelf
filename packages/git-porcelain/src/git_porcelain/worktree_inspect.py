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

from git_porcelain.errors import GitError

if TYPE_CHECKING:
    from git_porcelain.api import Worktree
    from git_porcelain.api_results import Sha

__all__ = ["Checkout", "NotListed", "Pointer", "Redirected", "WorktreeProblem", "inspect", "pointer"]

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
    """The pointer is not the layout git writes, or names another repository than the one asked; ``reason`` says which."""

    reason: str


@dataclass(frozen=True)
class NotListed:
    """The pointer is sound but git does not list the worktree."""


class _Refusal(GitError):  # noqa: N818 -- internal
    """The first rule a pointer breaks."""


def _small(path: Path) -> str:
    """A regular file of at most ``_POINTER_CAP`` bytes as stripped UTF-8 text; anything else is refused."""
    try:
        entry = os.lstat(path)
        if not stat.S_ISREG(entry.st_mode) or entry.st_size > _POINTER_CAP:
            msg = f"{path.name} is not a small regular file"
            raise _Refusal(msg)
        return path.read_bytes().decode("utf-8").strip()
    except (OSError, UnicodeDecodeError) as error:
        msg = f"{path.name} is unreadable"
        raise _Refusal(msg) from error


def _unredirected(path: Path) -> Path:
    """``path`` resolved, when resolving moved it nowhere (no symlink on the way); a symlink on the way is refused."""
    resolved = path.resolve()
    if resolved != Path(os.path.normpath(path)):
        msg = f"{path} passes through a symlink"
        raise _Refusal(msg)
    return resolved


def _verified(checkout: Path) -> Pointer:
    if checkout.resolve() != checkout:
        msg = "the worktree path passes through a symlink"
        raise _Refusal(msg)
    dotgit = checkout / ".git"
    found = _GITDIR.fullmatch(_small(dotgit))
    if found is None:
        msg = ".git is not a gitdir pointer"
        raise _Refusal(msg)
    gitdir = _unredirected(checkout / found[1].strip())
    if gitdir.is_relative_to(checkout) or not gitdir.is_dir():
        msg = "the git directory is inside the worktree or not a folder"
        raise _Refusal(msg)
    shared = _unredirected(gitdir / _small(gitdir / "commondir"))
    if shared.is_relative_to(checkout) or gitdir.parent != shared / "worktrees":
        msg = "the git directory is not directly under the common directory's worktrees folder"
        raise _Refusal(msg)
    if (gitdir / _small(gitdir / "gitdir")).resolve() != dotgit:
        msg = "the git directory does not point back at this worktree"
        raise _Refusal(msg)
    return Pointer(gitdir, shared)


def pointer(checkout: Path) -> Pointer | Redirected:
    """What ``<checkout>/.git`` names, if it is exactly the layout described in the module; else why it is not."""
    try:
        return _verified(checkout)
    except _Refusal as refusal:
        return Redirected(str(refusal))


def inspect(wt: Worktree, found: Pointer | Redirected) -> Checkout | Redirected | NotListed:
    """``wt`` through ``found``, the verified pointer: the repository must be the one the pointer names, and git must list
    ``wt.path``. The dirty read is one status."""
    if isinstance(found, Redirected):
        return found
    if wt.repo.identity().common_dir != found.common:
        return Redirected("the pointer names another repository")
    info = next((each for each in wt.repo.worktrees() if each.path == wt.path), None)
    if info is None:
        return NotListed()
    return Checkout(info.head, info.branch, wt.dirty().raw, found.gitdir)
