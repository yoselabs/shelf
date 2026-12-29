from __future__ import annotations

from typing import TYPE_CHECKING

from git_porcelain import fake_flow
from git_porcelain.errors import MissingRevision
from git_porcelain.fake_store import ancestors
from git_porcelain.push_refs_results import RefLease, RefRefused, RefTaken
from git_porcelain.push_validation import validate_edits
from git_porcelain.remote_failure import RemoteError, classify_remote_failure

if TYPE_CHECKING:
    from collections.abc import Sequence

    from git_porcelain.fake_store import RepoState
    from git_porcelain.push_refs_results import PushEdit, RefOutcome


def send(state: RepoState, remote: str, edits: Sequence[PushEdit], *, atomic: bool) -> tuple[RefOutcome, ...]:
    edits = tuple(edits)
    validate_edits(remote, edits)
    name = next((key for key, url in state.remotes.items() if url == remote), remote)
    there = fake_flow.remote_state(state, name)
    failure = state.hooks.push_transport_failure
    if isinstance(there, str) or failure is not None:
        message = there if isinstance(there, str) else failure or "push transport failed"
        raise RemoteError(message, reason=classify_remote_failure(message))
    outcomes = tuple(_outcome(state, there, edit) for edit in edits)
    if atomic and any(isinstance(outcome, RefRefused) for outcome in outcomes):
        return tuple(
            outcome if isinstance(outcome, RefRefused) else RefRefused(outcome.ref, "[rejected] (atomic push failed)")
            for outcome in outcomes
        )
    for edit, outcome in zip(edits, outcomes, strict=True):
        if isinstance(outcome, RefTaken):
            there.store.absorb(state.store)
            if edit.new is None:
                there.refs.pop(edit.ref, None)
            else:
                there.refs[edit.ref] = edit.new
            if edit.ref.startswith("refs/heads/"):
                tracking = f"refs/remotes/{name}/{edit.ref.removeprefix('refs/heads/')}"
                if edit.new is None:
                    state.refs.pop(tracking, None)
                else:
                    state.refs[tracking] = edit.new
    return tuple(outcomes)


def _outcome(state: RepoState, there: RepoState, edit: PushEdit) -> RefOutcome:
    if edit.new is not None and edit.new not in state.store.commits:
        msg = f"push source commit is missing: {edit.new}"
        raise MissingRevision(msg)
    old = there.refs.get(edit.ref)
    if old == edit.new and edit.new is not None:
        return RefTaken(edit.ref)
    if isinstance(edit, RefLease) and old != edit.expected:
        return RefRefused(edit.ref, "[rejected] (stale info)")
    if not isinstance(edit, RefLease) and old is not None and old not in ancestors(state.store, edit.new):
        return RefRefused(edit.ref, "[rejected] (non-fast-forward)")
    if there.hooks.refuse_receive:
        return RefRefused(edit.ref, "[remote rejected] (pre-receive hook declined)")
    if _denies_rewrite(state, there, edit):
        return RefRefused(edit.ref, "[remote rejected] (non-fast-forward)")
    return RefTaken(edit.ref)


def _denies_rewrite(state: RepoState, there: RepoState, edit: PushEdit) -> bool:
    old = there.refs.get(edit.ref)
    if not edit.ref.startswith("refs/heads/") or old is None or edit.new is None:
        return False
    return there.config.get("receive.denynonfastforwards") == "true" and old not in ancestors(state.store, edit.new)
