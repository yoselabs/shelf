from __future__ import annotations

from typing import TYPE_CHECKING

from git_porcelain import (
    real_capture,
    real_checkout,
    real_commands,
    real_merge,
    real_observe,
    real_operations,
    real_read,
    real_remote,
    real_write,
    worktree_inspect,
)
from git_porcelain.api import DEFAULT_TIMEOUT
from git_porcelain.derived import DerivedWorktree
from git_porcelain.real_push_refs import send
from git_porcelain.remote_validation import validate_push

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence
    from pathlib import Path
    from typing import Literal

    from git_porcelain.api import (
        CommandResult,
        Diff,
        Dirty,
        Health,
        MergeStarted,
        PushResult,
        RebaseResult,
        RecordResult,
        Released,
        Sha,
        Snapshot,
        StillHeld,
        TakeResult,
        TreeId,
        UpToDate,
    )
    from git_porcelain.push_refs_results import PushEdit, RefOutcome
    from git_porcelain.real_done import Done
    from git_porcelain.real_protocols import RunningRepo
    from git_porcelain.worktree_inspect import Checkout, NotListed, Redirected

__all__ = ["RealWorktree"]


class RealWorktree(DerivedWorktree):
    def __init__(self, repo: RunningRepo, path: Path) -> None:
        self.repo = repo
        self.path = path

    def run(self, *args: str, pin: bool = True, stdin: str | None = None, env: Mapping[str, str] | None = None) -> Done:
        return self.repo.run(self.path, *args, pin=pin, stdin=stdin, env=env)

    def try_run(self, *args: str, pin: bool = True, stdin: str | None = None, env: Mapping[str, str] | None = None) -> Done:
        return self.repo.try_run(self.path, *args, pin=pin, stdin=stdin, env=env)

    def health(self) -> Health:
        return real_read.health(self)

    def stage(self, paths: Sequence[str]) -> None:
        real_operations.stage(self, paths)

    def stage_pathspec(self, patterns: Sequence[str]) -> None:
        real_operations.stage_pathspec(self, patterns)

    def stage_tracked(self) -> None:
        real_operations.stage_tracked(self)

    def merge_ff(self, rev: str) -> None:
        real_operations.merge_ff(self, rev)

    def branch(self) -> str | None:
        return real_checkout.branch(self)

    def checkout(self, ref: str) -> None:
        real_checkout.checkout(self, ref)

    def checkout_new(self, branch: str, start: str = "HEAD") -> None:
        real_checkout.checkout_new(self, branch, start)

    def clean(self, keep: Sequence[str] = ()) -> None:
        real_checkout.clean(self, keep)

    def clean_ignored(self, keep: Sequence[str] = ()) -> None:
        real_checkout.clean_ignored(self, keep)

    def clean_nested(self, keep: Sequence[str] = ()) -> None:
        real_checkout.clean_nested(self, keep)

    def reset(self, rev: str, *, mode: Literal["soft", "mixed", "hard"] = "mixed") -> None:
        real_checkout.reset(self, rev, mode=mode)

    def checkout_force(self, branch: str, start: str) -> None:
        real_checkout.checkout_force(self, branch, start)

    def snapshot(self, base: str, *, inputs: Sequence[str] = ()) -> Snapshot:
        return real_read.snapshot(self, base, inputs=inputs)

    def exclude(self, patterns: Sequence[str]) -> None:
        real_write.exclude_worktree(self, patterns)

    def capture(self) -> TreeId:
        return real_capture.capture(self)

    def diff(self, a: str, b: str, *, include: Sequence[str] = (), exclude: Sequence[str] = (), cap: int | None = None) -> Diff:
        return real_read.diff(self, a, b, include=tuple(include), exclude=tuple(exclude), cap=cap)

    def dirty(self, base: str | None = None, *, ignored_under: Sequence[str] = ()) -> Dirty:
        return real_read.dirty(self, base=base, ignored_under=tuple(ignored_under))

    def record(
        self,
        message: str,
        *,
        paths: Literal["own", "all", "tracked", "staged"] = "own",
        base: str | None = None,
    ) -> RecordResult:
        return real_write.record(self, message, paths=paths, base=base, hooks=False, allow_empty=False)

    def record_with_hooks(
        self,
        message: str,
        *,
        paths: Literal["own", "all", "tracked", "staged"] = "own",
        base: str | None = None,
    ) -> RecordResult:
        return real_write.record(self, message, paths=paths, base=base, hooks=True, allow_empty=False)

    def record_empty(self, message: str) -> RecordResult:
        return real_write.record(self, message, paths="staged", base=None, hooks=False, allow_empty=True)

    def amend(self, message: str = "") -> RecordResult:
        return real_write.amend(self, message)

    def take_branch(self, branch: str, base: str, *, clean_keep: Sequence[str] | None = None, track: str | None = None) -> TakeResult:
        return real_write.take_branch(self, branch=branch, base=base, clean_keep=clean_keep, track=track)

    def restart_branch(
        self,
        branch: str,
        base: str,
        *,
        keep_aside_as: str | None = None,
        clean_keep: Sequence[str] | None = None,
        track: str | None = None,
    ) -> TakeResult:
        return real_write.restart_branch(self, branch=branch, base=base, keep_aside_as=keep_aside_as, clean_keep=clean_keep, track=track)

    def release_branch(self, holder: Path) -> Released | StillHeld:
        return real_write.release_branch(self, holder)

    def park(self, base: str, *, clean_keep: Sequence[str] | None = None) -> Sha:
        return real_write.park(self, base, clean_keep)

    def rebase_onto(
        self,
        base: str,
        *,
        squash_message: str | None = None,
        update_refs: bool | None = None,
    ) -> RebaseResult:
        return real_write.rebase_onto(self, base, squash_message, update_refs=update_refs)

    def rebase(self, base: str, *, update_refs: bool | None = None) -> CommandResult:
        return real_commands.rebase(self, base, update_refs=update_refs)

    def start_merge(self, rev: str) -> MergeStarted | UpToDate:
        return real_merge.start_merge(self, rev)

    def merging(self) -> bool:
        return real_merge.merging(self)

    def finish_merge(self, message: str) -> Sha:
        return real_merge.finish_merge(self, message)

    def abort_merge(self) -> None:
        real_merge.abort_merge(self)

    def rebasing(self) -> bool:
        return real_observe.rebasing(self)

    def unmerged(self) -> tuple[str, ...]:
        return real_observe.unmerged(self)

    def continue_rebase(self) -> CommandResult:
        return real_commands.continue_rebase(self)

    def resolve_and_continue(self) -> CommandResult:
        return real_commands.resolve_and_continue(self)

    def abort_rebase(self, *, restore_to: Sha | None = None) -> CommandResult:
        return real_commands.abort_rebase(self, restore_to=restore_to)

    def push_request(
        self,
        remote: str | None,
        refspecs: Sequence[str],
        *,
        options: Sequence[str] = (),
        hook_env: Mapping[str, str] | None = None,
        timeout: float | None = None,
    ) -> CommandResult:
        validate_push(remote, refspecs, options)
        return real_remote.push_request(self, remote, refspecs, options=options, hook_env=hook_env, timeout=timeout)

    def push_refspecs(
        self,
        remote: str,
        refspecs: Sequence[str],
        *,
        hook_env: Mapping[str, str] | None = None,
        timeout: float | None = None,
    ) -> PushResult:
        validate_push(remote, refspecs)
        return real_remote.push_refspecs(self, remote, refspecs, hook_env=hook_env, timeout=timeout)

    def push_lease(self, remote: str, refspec: str, *, timeout: float = DEFAULT_TIMEOUT) -> CommandResult:
        return real_remote.push_request(self, remote, [refspec], options=["--force-with-lease"], hook_env=None, timeout=timeout)

    def push_refs(self, remote: str, edits: Sequence[PushEdit], *, timeout: float = DEFAULT_TIMEOUT) -> tuple[RefOutcome, ...]:
        return send(self, remote, edits, ["--atomic"], timeout=timeout)

    def push_refs_partial(self, remote: str, edits: Sequence[PushEdit], *, timeout: float = DEFAULT_TIMEOUT) -> tuple[RefOutcome, ...]:
        return send(self, remote, edits, ["--no-atomic"], timeout=timeout)

    def lfs_push(self, remote: str, refs: Sequence[str], *, timeout: float = DEFAULT_TIMEOUT) -> CommandResult:
        return real_commands.command(self, ["lfs", "push", remote, *refs], timeout=timeout, timed_out="git lfs timed out after 60 min")

    def push(self, dst: str, *, remote: str = "origin", hook_env: Mapping[str, str] | None = None, head: Sha | None = None) -> PushResult:
        return real_write.push(self, dst, remote, hook_env, head)

    def inspect(self) -> Checkout | Redirected | NotListed:
        return worktree_inspect.inspect(self, worktree_inspect.pointer(self.path))

    def landed(self, base: str, title_suffix: str) -> Sha | None:
        return real_read.landed(self, base, title_suffix)

    def grep_tracked(self, term: str) -> tuple[str, ...]:
        return real_read.grep_tracked(self, term)
