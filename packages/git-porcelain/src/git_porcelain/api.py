from __future__ import annotations

from typing import TYPE_CHECKING, Final, Literal, Protocol

from git_porcelain.api_results import (
    BranchHeld,
    BranchTaken,
    Change,
    CommandResult,
    Conflict,
    Conflicted,
    Diff,
    Dirty,
    Health,
    HookRejected,
    LogEntry,
    MergeStarted,
    NothingToRecord,
    Offline,
    Pick,
    Pushed,
    PushResult,
    Rebased,
    RebaseResult,
    Recorded,
    RecordResult,
    Ref,
    RefEntry,
    RefMoved,
    RefRejected,
    Refs,
    RefUpdate,
    RefUpdated,
    Rejected,
    Relation,
    Released,
    RemoteRef,
    RemoteRefs,
    RemoteRejected,
    RepoIdentity,
    Sha,
    Snapshot,
    Squashed,
    SquashResult,
    StillHeld,
    Synced,
    SyncResult,
    TakeResult,
    Transient,
    Tree,
    TreeId,
    UpToDate,
    WorktreeInfo,
)
from git_porcelain.errors import GitUnavailable

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping, Sequence
    from pathlib import Path

    from git_porcelain.delivery_results import Observed, Outcome
    from git_porcelain.head_mark_results import Marked, Unmoved
    from git_porcelain.inspect_results import Checkout, NotListed, Redirected
    from git_porcelain.push_refs_results import PushEdit, RefOutcome
    from git_porcelain.rejection_results import Explanation

DEFAULT_TIMEOUT: Final = 3600.0

__all__ = [
    "DEFAULT_TIMEOUT",
    "BranchHeld",
    "BranchTaken",
    "Change",
    "CommandResult",
    "Conflict",
    "Conflicted",
    "Diff",
    "Dirty",
    "GitUnavailable",
    "Health",
    "HookRejected",
    "LogEntry",
    "MergeStarted",
    "NothingToRecord",
    "Offline",
    "Pick",
    "PushResult",
    "Pushed",
    "RebaseResult",
    "Rebased",
    "RecordResult",
    "Recorded",
    "Ref",
    "RefEntry",
    "RefMoved",
    "RefRejected",
    "RefUpdate",
    "RefUpdated",
    "Refs",
    "Rejected",
    "Relation",
    "Released",
    "RemoteRef",
    "RemoteRefs",
    "RemoteRejected",
    "Repo",
    "RepoIdentity",
    "Sha",
    "Snapshot",
    "SquashResult",
    "Squashed",
    "StillHeld",
    "SyncResult",
    "Synced",
    "TakeResult",
    "Transient",
    "Tree",
    "TreeId",
    "UpToDate",
    "Worktree",
    "WorktreeInfo",
]


class Repo(Protocol):
    def tag(self, name: str, rev: str) -> None: ...

    def count(self, include: Sequence[str], exclude: Sequence[str] = ()) -> int: ...

    def refs(self, prefixes: Sequence[str]) -> tuple[RefEntry, ...]: ...

    def ls_remote(self, remote: str, patterns: Sequence[str] = ()) -> RemoteRefs: ...

    def is_ancestor(self, a: str, b: str) -> bool: ...

    def merge_base(self, a: str, b: str) -> Sha | None: ...

    def cherry(self, upstream: str, head: str) -> tuple[Pick, ...]: ...

    def remote_url(self, remote: str) -> str: ...

    def remote_push_url(self, remote: str) -> str: ...

    def remote_urls(self, remote: str) -> tuple[str, ...]: ...

    def remote_push_urls(self, remote: str) -> tuple[str, ...]: ...

    def squash(self, onto: str, head: str, message: str) -> SquashResult: ...

    def commit_tree(self, tree: str, parents: Sequence[str], message: str, *, when: int | None = None) -> Sha: ...

    def empty_commit(self, message: str) -> Sha: ...

    def update_ref(self, ref: str, new: str, *, expected: str | None) -> RefUpdate: ...

    def fetch(self, remote: str = "origin", *, refspecs: Sequence[str] = (), timeout: float | None = None) -> CommandResult: ...

    def delete_remote_at(self, remote: str, ref: str, expected: Sha) -> CommandResult: ...

    def identity(self) -> RepoIdentity: ...

    def sync(self, remote: str = "origin") -> SyncResult: ...

    def relate(self, a: str, b: str) -> Relation: ...

    def history(
        self,
        revs: Sequence[str],
        *,
        not_on: Sequence[str] = (),
        limit: int | None = None,
        patch_equivalent_to: str | None = None,
    ) -> tuple[LogEntry, ...]: ...

    def branches(self, prefix: str = "") -> tuple[tuple[str, Sha], ...]: ...

    def rename_branch(self, old: str, new: str) -> None: ...

    def delete_branch(self, branch: str, *, expected: Sha) -> None: ...

    def commit(self, rev: str) -> Sha: ...

    def tree(self, rev: str) -> Tree | None: ...

    def read_regular(self, rev: str, path: str) -> bytes | None: ...

    def read_regular_many(self, rev: str, paths: Sequence[str]) -> dict[str, bytes | None]: ...

    def worktrees(self, *, with_dirty: bool = False) -> tuple[WorktreeInfo, ...]: ...

    def add_worktree(self, path: Path, rev: str) -> Worktree: ...

    def drop_worktree(self, path: Path) -> None: ...

    def discard_worktree(self, path: Path) -> None: ...

    def prune_worktrees(self) -> None: ...

    def worktree_state(self, path: Path) -> bytes | None: ...

    def exclude_locally(self, patterns: Sequence[str]) -> None: ...

    def worktree(self, path: Path) -> Worktree: ...

    def observe_delivery(
        self, sha: str, onto: str, base: str | None, *, remote: str = "origin", fetch_timeout: float | None = None
    ) -> Observed: ...

    def explain_rejection(self, remote: str, ref: str, sha: str) -> Explanation: ...

    def ref_collisions(self, ref: str) -> tuple[str, ...]: ...

    def remote_ref_collisions(self, remote: str, ref: str) -> tuple[str, ...]: ...


class Worktree(Protocol):
    path: Path

    def stage(self, paths: Sequence[str]) -> None: ...

    def stage_pathspec(self, patterns: Sequence[str]) -> None: ...

    def stage_tracked(self) -> None: ...

    def merge_ff(self, rev: str) -> None: ...

    def branch(self) -> str | None: ...

    def checkout(self, ref: str) -> None: ...

    def checkout_new(self, branch: str, start: str = "HEAD") -> None: ...

    def clean(self, keep: Sequence[str] = ()) -> None: ...

    def clean_ignored(self, keep: Sequence[str] = ()) -> None: ...

    def clean_nested(self, keep: Sequence[str] = ()) -> None: ...

    def reset(self, rev: str, *, mode: Literal["soft", "mixed", "hard"] = "mixed") -> None: ...

    def checkout_force(self, branch: str, start: str) -> None: ...

    @property
    def repo(self) -> Repo: ...

    def health(self) -> Health: ...

    def snapshot(self, base: str, *, inputs: Sequence[str] = ()) -> Snapshot: ...

    def exclude(self, patterns: Sequence[str]) -> None: ...

    def capture(self) -> TreeId: ...

    def diff(self, a: str, b: str, *, include: Sequence[str] = (), exclude: Sequence[str] = (), cap: int | None = None) -> Diff: ...

    def dirty(self, base: str | None = None, *, ignored_under: Sequence[str] = ()) -> Dirty: ...

    def record(
        self,
        message: str,
        *,
        paths: Literal["own", "all", "tracked", "staged"] = "own",
        base: str | None = None,
    ) -> RecordResult: ...

    def record_with_hooks(
        self,
        message: str,
        *,
        paths: Literal["own", "all", "tracked", "staged"] = "own",
        base: str | None = None,
    ) -> RecordResult: ...

    def record_empty(self, message: str) -> RecordResult: ...

    def amend(self, message: str = "") -> RecordResult: ...

    def take_branch(self, branch: str, base: str, *, clean_keep: Sequence[str] | None = None, track: str | None = None) -> TakeResult: ...

    def restart_branch(
        self,
        branch: str,
        base: str,
        *,
        keep_aside_as: str | None = None,
        clean_keep: Sequence[str] | None = None,
        track: str | None = None,
    ) -> TakeResult: ...

    def release_branch(self, holder: Path) -> Released | StillHeld: ...

    def park(self, base: str, *, clean_keep: Sequence[str] | None = None) -> Sha: ...

    def rebase_onto(
        self,
        base: str,
        *,
        squash_message: str | None = None,
        update_refs: bool | None = None,
    ) -> RebaseResult: ...

    def rebase(self, base: str, *, update_refs: bool | None = None) -> CommandResult: ...

    def continue_rebase(self) -> CommandResult: ...

    def resolve_and_continue(self) -> CommandResult: ...

    def abort_rebase(self, *, restore_to: Sha | None = None) -> CommandResult: ...

    def start_merge(self, rev: str) -> MergeStarted | UpToDate: ...

    def merging(self) -> bool: ...

    def finish_merge(self, message: str) -> Sha: ...

    def abort_merge(self) -> None: ...

    def rebasing(self) -> bool: ...

    def unmerged(self) -> tuple[str, ...]: ...

    def push_request(
        self,
        remote: str | None,
        refspecs: Sequence[str],
        *,
        options: Sequence[str] = (),
        hook_env: Mapping[str, str] | None = None,
        timeout: float | None = None,
    ) -> CommandResult: ...

    def push_refspecs(
        self,
        remote: str,
        refspecs: Sequence[str],
        *,
        hook_env: Mapping[str, str] | None = None,
        timeout: float | None = None,
    ) -> PushResult: ...

    def push_lease(self, remote: str, refspec: str, *, timeout: float = DEFAULT_TIMEOUT) -> CommandResult: ...

    def push_refs(self, remote: str, edits: Sequence[PushEdit], *, timeout: float = DEFAULT_TIMEOUT) -> tuple[RefOutcome, ...]: ...

    def push_refs_partial(self, remote: str, edits: Sequence[PushEdit], *, timeout: float = DEFAULT_TIMEOUT) -> tuple[RefOutcome, ...]: ...

    def lfs_push(self, remote: str, refs: Sequence[str], *, timeout: float = DEFAULT_TIMEOUT) -> CommandResult: ...

    def push(
        self, dst: str, *, remote: str = "origin", hook_env: Mapping[str, str] | None = None, head: Sha | None = None
    ) -> PushResult: ...

    def deliver(self, sha: str, onto: str, base: str | None, *, remote: str = "origin", fetch_timeout: float | None = None) -> Outcome: ...

    def mark_head(self, trailers: Iterable[tuple[str, str]], since: str | None) -> Marked | Unmoved: ...

    def inspect(self) -> Checkout | Redirected | NotListed: ...

    def landed(self, base: str, title_suffix: str) -> Sha | None: ...

    def grep_tracked(self, term: str) -> tuple[str, ...]: ...
