from __future__ import annotations

from typing import TYPE_CHECKING

from git_porcelain.errors import BranchPinned, MissingRevision
from git_porcelain.real_done import unavailable
from git_porcelain.revision_validation import validate_revisions

if TYPE_CHECKING:
    from collections.abc import Sequence
    from typing import Literal

    from git_porcelain.api import Sha
    from git_porcelain.real_protocols import RunningRepo, RunningWorktree


def branch(wt: RunningWorktree) -> str | None:
    done = wt.try_run("symbolic-ref", "--short", "-q", "HEAD")
    if done.rc == 1 and not done.out and not done.err:
        return None
    if done.rc:
        raise unavailable(("symbolic-ref",), done)
    return done.out.removesuffix("\n")


def resolve_commit(wt: RunningWorktree, ref: str) -> str:
    validate_revisions(ref)
    done = wt.try_run("rev-parse", "--verify", "--end-of-options", f"{ref}^{{commit}}")
    if done.rc:
        error = unavailable(("rev-parse",), done)
        if "Needed a single revision" in done.err or "expected commit type" in done.err:
            raise MissingRevision(str(error))
        raise error
    return done.out.strip()


def checkout(wt: RunningWorktree, ref: str) -> None:
    try:
        resolve_commit(wt, ref)
        wt.run("checkout", "-q", "--no-guess", ref, "--")
    finally:
        wt.repo.invalidate()


def checkout_new(wt: RunningWorktree, branch: str, start: str) -> None:
    try:
        target = resolve_commit(wt, start)
        wt.run("checkout", "-q", "-b", branch, target, "--")
    finally:
        wt.repo.invalidate()


def clean(wt: RunningWorktree, keep: Sequence[str]) -> None:
    _git_clean(wt, keep, "-fdq")


def clean_ignored(wt: RunningWorktree, keep: Sequence[str]) -> None:
    _git_clean(wt, keep, "-fdxq")


def clean_nested(wt: RunningWorktree, keep: Sequence[str]) -> None:
    _git_clean(wt, keep, "-ffdxq")


def _git_clean(wt: RunningWorktree, keep: Sequence[str], flags: str) -> None:
    try:
        wt.run("clean", flags, *(arg for pattern in keep for arg in ("-e", pattern)))
    finally:
        wt.repo.invalidate()


def reset(wt: RunningWorktree, rev: str, *, mode: Literal["soft", "mixed", "hard"]) -> None:
    if mode not in {"soft", "mixed", "hard"}:
        msg = f"unknown reset mode: {mode!r}"
        raise ValueError(msg)
    try:
        target = resolve_commit(wt, rev)
        wt.run("reset", "-q", f"--{mode}", target)
    finally:
        wt.repo.invalidate()


def checkout_force(wt: RunningWorktree, branch: str, start: str) -> None:
    try:
        target = resolve_commit(wt, start)
        wt.run("checkout", "-q", "-f", "-B", branch, target, "--")
    finally:
        wt.repo.invalidate()


def rename_branch(repo: RunningRepo, old: str, new: str) -> None:
    try:
        repo.run(repo.path, "rev-parse", "--git-dir")
        repo.run(repo.path, "branch", "-m", "--", old, new)
    finally:
        repo.invalidate()


def delete_branch(repo: RunningRepo, branch: str, *, expected: Sha) -> None:
    if not expected:
        msg = "expected must be a nonempty commit sha"
        raise ValueError(msg)
    try:
        repo.run(repo.path, "rev-parse", "--git-dir")
        for worktree in repo.worktrees():
            if worktree.branch == branch:
                msg = f"branch {branch!r} is checked out at {worktree.path}"
                raise BranchPinned(msg, str(worktree.path))
        repo.run(repo.path, "update-ref", "-d", f"refs/heads/{branch}", str(expected))
    finally:
        repo.invalidate()
