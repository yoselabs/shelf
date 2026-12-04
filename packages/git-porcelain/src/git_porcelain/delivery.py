"""The delivery rule: get exactly one commit onto a remote branch, never forced, and tell every other outcome apart.

``deliver`` (on a ``Worktree``) and ``observe_delivery`` (on a ``Repo``) read the remote's branch with one ``ls_remote`` and decide:

- the tip is the commit: delivered, already (a retry after a crash, or another writer, got there first);
- the tip is ``base``, the tip the caller expects: push exactly the commit (``head=``), never forced;
- anything else: fetch the branch, then the commit is an ancestor of the fetched tip (delivered; the tip contains it) or the branch
  ``Moved`` and the caller decides whether to rebuild its commit on the new tip. A commit the repository no longer holds is ``Gone``.

A push the remote answers ``RemoteRejected`` is read again by the same rule: the branch no longer at ``base`` was a lost race (the
loop goes on, ``ROUNDS`` pushes at most); the branch still at ``base`` is the remote's own policy, ``Refused``. Rejected for a stale tip
(``RefRejected``) is always a race. ``observe_delivery`` never writes a ref of the remote and never pushes: it is what a crash
reconciliation asks. ``base=None`` expects the branch to be absent (the commit creates it).

Reading the remote is a command that can fail: ``GitUnavailable`` propagates, so "could not read" is never confused with an outcome.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import TYPE_CHECKING, Final

from git_porcelain.api_results import HookRejected, Pushed, Rejected, RemoteRejected, Sha, Transient
from git_porcelain.errors import GitReadFailure, MissingRevision

if TYPE_CHECKING:
    from git_porcelain.api import Repo, Worktree
    from git_porcelain.api_results import PushResult

__all__ = [
    "ROUNDS",
    "AtBase",
    "Delivered",
    "DeliveryHow",
    "Gone",
    "HookRefused",
    "Moved",
    "NoTarget",
    "Observed",
    "Outcome",
    "Refused",
    "Unreachable",
    "deliver",
    "observe_delivery",
]

#: Pushes one ``deliver`` may make: a push that lost a race for the branch reads the remote again, a third loss is ``Moved``.
ROUNDS: Final = 3


class DeliveryHow(StrEnum):
    PUSHED = "pushed"
    ALREADY = "already"


@dataclass(frozen=True)
class Delivered:
    """``tip`` holds the commit: the commit itself (``how`` pushed, or found there), or the branch's later tip containing it."""

    how: DeliveryHow
    tip: Sha


@dataclass(frozen=True)
class AtBase:
    """The branch is still at the tip the caller expected: nothing is delivered yet."""


@dataclass(frozen=True)
class Moved:
    """The branch is at ``tip``, which does not contain the commit and is not the expected base."""

    tip: Sha


@dataclass(frozen=True)
class NoTarget:
    """The remote has no such branch, though the caller expected a tip."""


@dataclass(frozen=True)
class Gone:
    """The commit is no longer in this repository and the remote branch does not contain it."""


@dataclass(frozen=True)
class Refused:
    """The remote refused the push by its own policy: the branch is where it was, nothing was pushed."""

    tail: str


@dataclass(frozen=True)
class HookRefused:
    """A hook of this checkout refused the push (a driver that hardens its environment has none)."""

    tail: str


@dataclass(frozen=True)
class Unreachable:
    """The remote could not be reached (network, credentials): nothing was pushed, a rerun may succeed."""

    tail: str


Observed = Delivered | AtBase | Moved | NoTarget | Gone
Outcome = Delivered | Moved | NoTarget | Gone | Refused | HookRefused | Unreachable


def _tracking(remote: str, onto: str) -> tuple[str, str]:
    return f"refs/heads/{onto}", f"refs/remotes/{remote}/{onto}"


@dataclass(frozen=True)
class _Target:
    """What one delivery is about: the commit, the branch and the tip expected there."""

    sha: str
    onto: str
    base: str | None
    remote: str
    fetch_timeout: float | None


def _observed(repo: Repo, target: _Target) -> Observed:
    return observe_delivery(repo, target.sha, target.onto, target.base, remote=target.remote, fetch_timeout=target.fetch_timeout)


def _answered(repo: Repo, target: _Target, pushed: PushResult) -> Outcome | None:
    """The outcome a push answer settles; None for a stale tip (the branch moved during the push: read again)."""
    match pushed:
        case Pushed():
            return Delivered(DeliveryHow.PUSHED, Sha(target.sha))
        case Transient(tail=tail):
            return Unreachable(tail)
        case HookRejected(tail=tail):
            return HookRefused(tail)
        case RemoteRejected(tail=tail):
            again = _observed(repo, target)
            return Refused(tail) if isinstance(again, AtBase) else again
        case Rejected():
            return None


def observe_delivery(
    repo: Repo, sha: str, onto: str, base: str | None, *, remote: str = "origin", fetch_timeout: float | None = None
) -> Observed:
    """The remote's branch ``onto`` read by the rule, nothing pushed. Fetches the branch into its remote-tracking ref only when the
    tip is neither ``sha`` nor ``base``."""
    branch, tracking = _tracking(remote, onto)
    tip = next((ref.oid for ref in repo.ls_remote(remote, [branch]) if ref.name == branch), None)
    if tip == sha:
        return Delivered(DeliveryHow.ALREADY, Sha(sha))
    if tip == base:
        return AtBase()
    if tip is None:
        return NoTarget()
    repo.fetch(remote, refspecs=[f"+{branch}:{tracking}"], timeout=fetch_timeout)
    fetched = next((entry.sha for entry in repo.refs([tracking]) if entry.name == tracking), None)
    if fetched is None:
        return NoTarget()
    try:
        contained = fetched == sha or repo.is_ancestor(sha, fetched)
    except (MissingRevision, GitReadFailure):
        return Gone() if repo.tree(f"{sha}^{{commit}}") is None else Moved(fetched)
    return Delivered(DeliveryHow.ALREADY, fetched) if contained else Moved(fetched)


def deliver(wt: Worktree, sha: str, onto: str, base: str | None, *, remote: str = "origin", fetch_timeout: float | None = None) -> Outcome:
    """Put exactly ``sha`` on ``remote``'s branch ``onto`` by the rule above; a missing branch when ``base`` was expected is
    ``NoTarget``, nothing is created. ``fetch_timeout`` bounds the fetch (the repository's remote timeout bounds the push and the read)."""
    repo, target = wt.repo, _Target(sha, onto, base, remote, fetch_timeout)
    for _ in range(ROUNDS):
        seen = _observed(repo, target)
        if not isinstance(seen, AtBase):
            return seen
        if repo.tree(f"{sha}^{{commit}}") is None:
            return Gone()
        if (outcome := _answered(repo, target, wt.push(onto, remote=remote, head=Sha(sha)))) is not None:
            return outcome
    last = _observed(repo, target)
    return Refused("the branch kept changing during the delivery") if isinstance(last, AtBase) else last
