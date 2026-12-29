from __future__ import annotations

from typing import TYPE_CHECKING

from git_porcelain.api_results import MergeStarted, Sha, UpToDate
from git_porcelain.errors import UnmergedPaths, some
from git_porcelain.real_checkout import resolve_commit
from git_porcelain.real_done import unavailable
from git_porcelain.real_read import dirty, git_dir_of, head_of, unmerged
from git_porcelain.real_write import _identity_args

if TYPE_CHECKING:
    from git_porcelain.real_protocols import RunningWorktree

__all__ = ["abort_merge", "finish_merge", "merging", "start_merge"]


def merging(wt: RunningWorktree) -> bool:
    return wt.try_run("rev-parse", "-q", "--verify", "MERGE_HEAD").rc == 0


def _paused_rebase(wt: RunningWorktree) -> bool:
    gd = git_dir_of(wt)
    return (gd / "rebase-merge").is_dir() or (gd / "rebase-apply").is_dir()


def start_merge(wt: RunningWorktree, rev: str) -> MergeStarted | UpToDate:
    target = resolve_commit(wt, rev)
    if merging(wt) or _paused_rebase(wt):
        msg = "a merge or rebase is already under way here: finish or abort it first"
        raise ValueError(msg)
    if dirty(wt, None, ()).tracked:
        msg = "dirty: the tree has tracked changes"
        raise ValueError(msg)
    try:
        done = wt.try_run("merge", "--no-ff", "--no-commit", "--no-verify", "--no-edit", target)
        if merging(wt):
            return MergeStarted(Sha(target), unmerged(wt), output=done.output)
        if done.rc == 0:
            return UpToDate(done.output)
        raise unavailable(("merge",), done)
    finally:
        wt.repo.invalidate()


def finish_merge(wt: RunningWorktree, message: str) -> Sha:
    if not merging(wt):
        msg = "no merge is under way here"
        raise ValueError(msg)
    paths = unmerged(wt)
    if paths:
        text = f"the index has unresolved merge entries: {', '.join(paths)}"
        raise UnmergedPaths(text, paths)
    try:
        done = wt.repo.try_run(wt.path, *_identity_args(wt.repo), "commit", "-q", "--no-verify", "--allow-empty", "-m", message)
        if done.rc:
            raise unavailable(("commit",), done)
    finally:
        wt.repo.invalidate()
    return some(head_of(wt))


def abort_merge(wt: RunningWorktree) -> None:
    if not merging(wt):
        return
    try:
        done = wt.try_run("merge", "--abort")
        if done.rc:
            raise unavailable(("merge",), done)
    finally:
        wt.repo.invalidate()
