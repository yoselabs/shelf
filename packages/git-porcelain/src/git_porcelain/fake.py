from __future__ import annotations

from pathlib import Path, PurePath
from typing import TYPE_CHECKING, Literal, Self

from git_porcelain import fake_capture, fake_commands, fake_merging, fake_operations, fake_remote, fake_squash, worktree_inspect
from git_porcelain import fake_checkout as checkout_ops
from git_porcelain import fake_flow as flow
from git_porcelain import fake_read as read
from git_porcelain import fake_write as write
from git_porcelain.api import DEFAULT_TIMEOUT, CommandResult, Offline, Sha
from git_porcelain.derived import DerivedRepo, DerivedWorktree
from git_porcelain.errors import GitReadFailure, GitUnavailable, MissingRevision, NotARepo
from git_porcelain.fake_bare import FakeRemote
from git_porcelain.fake_diff import grep_files
from git_porcelain.fake_ops import branch_ref, clean, clean_ignored, clean_nested, hard_to
from git_porcelain.fake_plumbing import FakePlumbing
from git_porcelain.fake_store import CheckoutState, Hooks, RepoState
from git_porcelain.fake_worktrees import worktree_state
from git_porcelain.remote_validation import validate_push
from git_porcelain.revision_validation import validate_revisions
from git_porcelain.worktree_inspect import Pointer

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from git_porcelain.api import (
        Diff,
        Dirty,
        Health,
        LogEntry,
        MergeStarted,
        Pick,
        PushResult,
        RebaseResult,
        RecordResult,
        RefEntry,
        RefUpdate,
        Relation,
        Released,
        RemoteRefs,
        RepoIdentity,
        Snapshot,
        SquashResult,
        StillHeld,
        SyncResult,
        TakeResult,
        Tree,
        TreeId,
        UpToDate,
        WorktreeInfo,
    )
    from git_porcelain.worktree_inspect import Checkout, NotListed, Redirected

__all__ = ["FakeRemote", "FakeRepo", "FakeWorktree"]


class FakeRepo(DerivedRepo):
    def __init__(self, state: RepoState, path: Path) -> None:
        self._state = state
        self.path = path

    @classmethod
    def init(cls, path: Path, *, branch: str = "main", config: dict[str, str] | None = None) -> Self:
        state = RepoState(common=path, config={k.lower(): v for k, v in (config or {}).items()})
        state.worktrees[path] = CheckoutState(path, branch_ref(branch), main=True)
        return cls(state, path)

    @classmethod
    def clone(cls, remote: FakeRemote, path: Path) -> Self:
        branch = remote.default_branch
        state = RepoState(common=path, remotes={"origin": remote.url}, remote_repos={"origin": remote.state})
        state.config[f"branch.{branch}.remote"] = "origin"
        state.config[f"branch.{branch}.merge"] = f"refs/heads/{branch}"
        wt = CheckoutState(path, branch_ref(branch), main=True)
        state.worktrees[path] = wt
        if isinstance(fetched := flow.fetch(state, "origin"), Offline):
            raise GitUnavailable(fetched.output)
        tip = state.refs.get(f"refs/remotes/origin/{branch}")
        if tip is not None:
            state.refs[branch_ref(branch)] = tip
            state.symbolic_refs["refs/remotes/origin/HEAD"] = f"refs/remotes/origin/{branch}"
            hard_to(state, wt, state.store.commits[tip].files, {})
        return cls(state, path)

    def add_remote(self, name: str, remote: FakeRemote) -> None:
        self._state.remotes[name] = remote.url
        self._state.remote_repos[name] = remote.state

    def set_remote_url(self, name: str, url: str) -> None:
        self._state.remotes[name] = url
        self._state.remote_repos.pop(name, None)

    def set_config(self, key: str, value: str) -> None:
        self._state.config[key.lower()] = value
        self._state.more_config.pop(key.lower(), None)

    def add_config(self, key: str, value: str) -> None:
        name = key.lower()
        first = name in self._state.config or any(name == f"remote.{remote}.url" for remote in self._state.remotes)
        if first:
            self._state.more_config.setdefault(name, []).append(value)
        else:
            self._state.config[name] = value

    def plumbing(self) -> FakePlumbing:
        return FakePlumbing(self._state)

    @property
    def hooks(self) -> Hooks:
        return self._state.hooks

    def drop_checkout(self, path: Path) -> None:
        self._state.worktrees[path].missing = True

    def tag(self, name: str, rev: str) -> None:
        fake_operations.tag(self._state, self._anchor(), name, rev)

    def count(self, include: Sequence[str], exclude: Sequence[str] = ()) -> int:
        return fake_operations.count(self._state, self._anchor(), include, exclude)

    def refs(self, prefixes: Sequence[str]) -> tuple[RefEntry, ...]:
        self._anchor()
        return fake_operations.refs(self._state, prefixes)

    def ls_remote(self, remote: str, patterns: Sequence[str] = ()) -> RemoteRefs:
        self._anchor()
        return fake_operations.ls_remote(self._state, remote, patterns)

    def is_ancestor(self, a: str, b: str) -> bool:
        return read.is_ancestor(self._state, self._read_anchor(), a, b)

    def merge_base(self, a: str, b: str) -> Sha | None:
        try:
            return read.relate(self._state, self._read_anchor(), a, b).merge_base
        except MissingRevision:
            return None

    def cherry(self, upstream: str, head: str) -> tuple[Pick, ...]:
        return read.cherry(self._state, self._anchor(), upstream, head)

    def remote_url(self, remote: str) -> str:
        self._read_anchor()
        return fake_remote.remote_urls(self._state, remote)[0]

    def remote_push_url(self, remote: str) -> str:
        self._read_anchor()
        return fake_remote.remote_push_urls(self._state, remote)[0]

    def remote_urls(self, remote: str) -> tuple[str, ...]:
        self._read_anchor()
        return fake_remote.remote_urls(self._state, remote)

    def remote_push_urls(self, remote: str) -> tuple[str, ...]:
        self._read_anchor()
        return fake_remote.remote_push_urls(self._state, remote)

    def squash(self, onto: str, head: str, message: str) -> SquashResult:
        return fake_squash.squash(self._state, self._anchor(), onto, head, message)

    def commit_tree(self, tree: str, parents: Sequence[str], message: str, *, when: int | None = None) -> Sha:
        return fake_capture.commit_tree(self._state, self._anchor(), tree, tuple(parents), message, when=when)

    def update_ref(self, ref: str, new: str, *, expected: str | None) -> RefUpdate:
        return fake_capture.update_ref(self._state, self._anchor(), ref, new, expected)

    def fetch(self, remote: str = "origin", *, refspecs: Sequence[str] = (), timeout: float | None = None) -> CommandResult:
        _ = timeout
        self._anchor()
        return fake_remote.fetch(self._state, remote, refspecs)

    def delete_remote_at(self, remote: str, ref: str, expected: Sha) -> CommandResult:
        self._anchor()
        return fake_remote.delete_remote_at(self._state, remote, ref, expected)

    def _anchor(self) -> CheckoutState:
        return FakeWorktree(self, self.path).state()

    def _read_anchor(self) -> CheckoutState:
        try:
            return self._anchor()
        except GitUnavailable as exc:
            raise GitReadFailure(str(exc)) from exc

    def identity(self) -> RepoIdentity:
        self._anchor()
        return read.identity(self._state)

    def sync(self, remote: str = "origin") -> SyncResult:
        self._anchor()
        return flow.fetch(self._state, remote)

    def relate(self, a: str, b: str) -> Relation:
        return read.relate(self._state, self._anchor(), a, b)

    def history(
        self,
        revs: Sequence[str],
        *,
        not_on: Sequence[str] = (),
        limit: int | None = None,
        patch_equivalent_to: str | None = None,
    ) -> tuple[LogEntry, ...]:
        return read.history(self._state, self._anchor(), revs, not_on=not_on, limit=limit, patch_equivalent_to=patch_equivalent_to)

    def branches(self, prefix: str = "") -> tuple[tuple[str, Sha], ...]:
        self._anchor()
        return read.branches(self._state, prefix)

    def rename_branch(self, old: str, new: str) -> None:
        checkout_ops.rename_branch(self._state, self._anchor(), old, new)

    def delete_branch(self, branch: str, *, expected: Sha) -> None:
        self._anchor()
        checkout_ops.delete_branch(self._state, branch, expected=expected)

    def commit(self, rev: str) -> Sha:
        return Sha(read.resolve_commit(self._state, self._anchor(), rev))

    def tree(self, rev: str) -> Tree | None:
        return read.tree(self._state, self._anchor(), rev)

    def read_regular(self, rev: str, path: str) -> bytes | None:
        return read.read_regular(self._state, self._anchor(), rev, path)

    def read_regular_many(self, rev: str, paths: Sequence[str]) -> dict[str, bytes | None]:
        return read.read_regular_many(self._state, self._anchor(), rev, paths)

    def worktrees(self, *, with_dirty: bool = False) -> tuple[WorktreeInfo, ...]:
        self._anchor()
        return read.worktrees(self._state, with_dirty=with_dirty)

    def add_worktree(self, path: Path, rev: str) -> FakeWorktree:
        wt = self._anchor()
        flow.worktree_add(self._state, path, read.resolve_commit(self._state, wt, rev))
        return FakeWorktree(self, path)

    def drop_worktree(self, path: Path) -> None:
        self._anchor()
        flow.worktree_remove(self._state, path)

    def discard_worktree(self, path: Path) -> None:
        self._anchor()
        flow.worktree_discard(self._state, path)

    def prune_worktrees(self) -> None:
        self._anchor()
        for gone in [p for p, w in self._state.worktrees.items() if w.missing and not w.main]:
            del self._state.worktrees[gone]

    def worktree_state(self, path: Path) -> bytes | None:
        return worktree_state(self._state, path)

    def exclude_locally(self, patterns: Sequence[str]) -> None:
        self._anchor()
        self._state.info_exclude += [p for p in dict.fromkeys(patterns) if p not in self._state.info_exclude]

    def worktree(self, path: Path) -> FakeWorktree:
        return FakeWorktree(self, path)


class FakeWorktree(DerivedWorktree):
    def __init__(self, repo: FakeRepo, path: Path) -> None:
        self.repo = repo
        self.path = path

    def _find(self) -> CheckoutState | None:
        best: CheckoutState | None = None
        for wt in self.repo._state.worktrees.values():  # noqa: SLF001
            if PurePath(wt.path) in {self.path, *self.path.parents} and (best is None or len(wt.path.parts) > len(best.path.parts)):
                best = wt
        return best

    def state(self) -> CheckoutState:
        found = self._find()
        if found is None or found.missing:
            msg = f"git exited 128: fatal: not a git repository: {self.path}"
            raise NotARepo(msg)
        return found

    @property
    def _repo(self) -> RepoState:
        return self.repo._state  # noqa: SLF001

    def write_file(self, rel: str, text: str | bytes) -> None:
        self.state().files[rel] = text.encode() if isinstance(text, str) else text

    def read_file(self, rel: str) -> str | None:
        data = self.state().files.get(rel)
        return None if data is None else data.decode()

    def remove_file(self, rel: str) -> None:
        self.state().files.pop(rel, None)

    def write_markers(self, rel: str) -> None:
        self.write_file(rel, "<<<<<<< ours\nmine\n=======\ntheirs\n>>>>>>> theirs\n")

    def redirect_toplevel(self, elsewhere: Path) -> None:
        self.state().toplevel = elsewhere

    def lock_index(self) -> None:
        self.state().index_locked = True

    def health(self) -> Health:
        return read.health(self._repo, self._find(), self.path)

    def stage(self, paths: Sequence[str]) -> None:
        fake_operations.stage(self._repo, self.state(), paths)

    def stage_pathspec(self, patterns: Sequence[str]) -> None:
        fake_operations.stage_pathspec(self._repo, self.state(), patterns)

    def stage_tracked(self) -> None:
        wt = self.state()
        fake_operations.stage(self._repo, wt, list(wt.index))

    def merge_ff(self, rev: str) -> None:
        self.repo.plumbing().merge_ff(self.path, rev, ambient={})

    def branch(self) -> str | None:
        return checkout_ops.branch(self.state())

    def checkout(self, ref: str) -> None:
        checkout_ops.checkout(self._repo, self.state(), ref)

    def checkout_new(self, branch: str, start: str = "HEAD") -> None:
        checkout_ops.checkout_new(self._repo, self.state(), branch, start)

    def clean(self, keep: Sequence[str] = ()) -> None:
        clean(self._repo, self.state(), keep)

    def clean_ignored(self, keep: Sequence[str] = ()) -> None:
        clean_ignored(self.state(), keep)

    def clean_nested(self, keep: Sequence[str] = ()) -> None:
        clean_nested(self.state(), keep)

    def reset(self, rev: str, *, mode: Literal["soft", "mixed", "hard"] = "mixed") -> None:
        checkout_ops.reset(self._repo, self.state(), rev, mode=mode)

    def checkout_force(self, branch: str, start: str) -> None:
        checkout_ops.checkout_force(self._repo, self.state(), branch, start)

    def snapshot(self, base: str, *, inputs: Sequence[str] = ()) -> Snapshot:
        return read.snapshot(self._repo, self.state(), base, inputs=inputs)

    def exclude(self, patterns: Sequence[str]) -> None:
        wt = self.state()
        wt.exclude += [p for p in dict.fromkeys(patterns) if p not in wt.exclude]

    def start_merge(self, rev: str) -> MergeStarted | UpToDate:
        return fake_merging.start_merge(self._repo, self.state(), rev)

    def merging(self) -> bool:
        return self.state().merge_head is not None

    def finish_merge(self, message: str) -> Sha:
        return fake_merging.finish_merge(self._repo, self.state(), message)

    def abort_merge(self) -> None:
        fake_merging.abort_merge(self._repo, self.state())

    def capture(self) -> TreeId:
        return fake_capture.capture(self._repo, self.state())

    def diff(self, a: str, b: str, *, include: Sequence[str] = (), exclude: Sequence[str] = (), cap: int | None = None) -> Diff:
        return read.diff(self._repo, self.state(), a, b, include=tuple(include), exclude=tuple(exclude), cap=cap)

    def dirty(self, base: str | None = None, *, ignored_under: Sequence[str] = ()) -> Dirty:
        return read.dirty(self._repo, self.state(), base=base, ignored_under=tuple(ignored_under))

    def record(
        self,
        message: str,
        *,
        paths: Literal["own", "all", "tracked", "staged"] = "own",
        base: str | None = None,
    ) -> RecordResult:
        return write.record(self._repo, self.state(), message, paths=paths, base=base, hooks=False, allow_empty=False)

    def record_with_hooks(
        self,
        message: str,
        *,
        paths: Literal["own", "all", "tracked", "staged"] = "own",
        base: str | None = None,
    ) -> RecordResult:
        return write.record(self._repo, self.state(), message, paths=paths, base=base, hooks=True, allow_empty=False)

    def record_empty(self, message: str) -> RecordResult:
        return write.record(self._repo, self.state(), message, paths="staged", base=None, hooks=False, allow_empty=True)

    def amend(self, message: str = "") -> RecordResult:
        return write.amend(self._repo, self.state(), message)

    def take_branch(self, branch: str, base: str, *, clean_keep: Sequence[str] | None = None, track: str | None = None) -> TakeResult:
        return write.take_branch(self._repo, self.state(), branch=branch, base=base, clean_keep=clean_keep, track=track)

    def restart_branch(
        self,
        branch: str,
        base: str,
        *,
        keep_aside_as: str | None = None,
        clean_keep: Sequence[str] | None = None,
        track: str | None = None,
    ) -> TakeResult:
        return write.restart_branch(
            self._repo, self.state(), branch=branch, base=base, keep_aside_as=keep_aside_as, clean_keep=clean_keep, track=track
        )

    def release_branch(self, holder: Path) -> Released | StillHeld:
        return write.release_branch(self._repo, self.state(), holder)

    def park(self, base: str, *, clean_keep: Sequence[str] | None = None) -> Sha:
        return write.park(self._repo, self.state(), base, clean_keep)

    def rebase_onto(
        self,
        base: str,
        *,
        squash_message: str | None = None,
        update_refs: bool | None = None,
    ) -> RebaseResult:
        return write.rebase_onto(self._repo, self.state(), base, squash_message, update_refs=update_refs)

    def rebase(self, base: str, *, update_refs: bool | None = None) -> CommandResult:
        return fake_commands.rebase(self._repo, self.state(), base, update_refs=update_refs)

    def rebasing(self) -> bool:
        try:
            return self.state().rebase is not None
        except GitUnavailable as exc:
            raise GitReadFailure(str(exc)) from exc

    def unmerged(self) -> tuple[str, ...]:
        try:
            return tuple(sorted(self.state().unmerged, key=lambda path: path.encode("utf-8", "surrogateescape")))
        except GitUnavailable as exc:
            raise GitReadFailure(str(exc)) from exc

    def continue_rebase(self) -> CommandResult:
        return fake_commands.continue_rebase(self._repo, self.state())

    def resolve_and_continue(self) -> CommandResult:
        return fake_commands.resolve_and_continue(self._repo, self.state())

    def abort_rebase(self, *, restore_to: Sha | None = None) -> CommandResult:
        return fake_commands.abort_rebase(self._repo, self.state(), restore_to=restore_to)

    def push_request(
        self,
        remote: str | None,
        refspecs: Sequence[str],
        *,
        options: Sequence[str] = (),
        hook_env: Mapping[str, str] | None = None,
        timeout: float | None = None,
    ) -> CommandResult:
        _ = timeout
        validate_push(remote, refspecs, options)
        return fake_remote.push_request(self._repo, self.state(), remote, refspecs, options=options, hook_env=hook_env)

    def push_refspecs(
        self,
        remote: str,
        refspecs: Sequence[str],
        *,
        hook_env: Mapping[str, str] | None = None,
        timeout: float | None = None,
    ) -> PushResult:
        _ = timeout
        validate_push(remote, refspecs)
        return fake_remote.push_refspecs(self._repo, self.state(), remote, refspecs, hook_env=hook_env)

    def push_lease(self, remote: str, refspec: str, *, timeout: float = DEFAULT_TIMEOUT) -> CommandResult:
        _ = timeout
        return fake_remote.push_request(self._repo, self.state(), remote, [refspec], options=["--force-with-lease"], hook_env=None)

    def lfs_push(self, remote: str, refs: Sequence[str], *, timeout: float = DEFAULT_TIMEOUT) -> CommandResult:
        _ = remote, refs, timeout
        self.state()
        if self._repo.hooks.lfs_spawn_failure is not None:
            raise GitUnavailable(self._repo.hooks.lfs_spawn_failure)
        if not self._repo.hooks.lfs_available:
            return CommandResult(ok=False, output="git: 'lfs' is not a git command")
        if self._repo.hooks.lfs_push_failure is not None:
            return CommandResult(ok=False, output=self._repo.hooks.lfs_push_failure)
        return CommandResult(ok=True, output="")

    def push(self, dst: str, *, remote: str = "origin", hook_env: Mapping[str, str] | None = None, head: Sha | None = None) -> PushResult:
        return flow.push(self._repo, self.state(), dst, remote, hook_env or {}, head=head)

    def inspect(self) -> Checkout | Redirected | NotListed:
        common = self.repo.identity().common_dir
        return worktree_inspect.inspect(self, Pointer(common / "worktrees" / self.path.name, common))

    def landed(self, base: str, title_suffix: str) -> Sha | None:
        validate_revisions(base)
        wt = self.state()
        tip = self._repo.head_sha(wt)
        if tip is None or not self._repo.store.commits[tip].message.partition("\n")[0].endswith(title_suffix):
            return None
        return Sha(tip) if read.relate(self._repo, wt, tip, base).ahead == 0 else None

    def grep_tracked(self, term: str) -> tuple[str, ...]:
        return tuple(grep_files(self.state(), term))
