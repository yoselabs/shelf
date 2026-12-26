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

ROUNDS: Final = 3


class DeliveryHow(StrEnum):
    PUSHED = "pushed"
    ALREADY = "already"


@dataclass(frozen=True)
class Delivered:
    how: DeliveryHow
    tip: Sha


@dataclass(frozen=True)
class AtBase:
    pass


@dataclass(frozen=True)
class Moved:
    tip: Sha


@dataclass(frozen=True)
class NoTarget:
    pass


@dataclass(frozen=True)
class Gone:
    pass


@dataclass(frozen=True)
class Refused:
    tail: str


@dataclass(frozen=True)
class HookRefused:
    tail: str


@dataclass(frozen=True)
class Unreachable:
    tail: str


Observed = Delivered | AtBase | Moved | NoTarget | Gone
Outcome = Delivered | Moved | NoTarget | Gone | Refused | HookRefused | Unreachable


def _tracking(remote: str, onto: str) -> tuple[str, str]:
    return f"refs/heads/{onto}", f"refs/remotes/{remote}/{onto}"


@dataclass(frozen=True)
class _Target:
    sha: str
    onto: str
    base: str | None
    remote: str
    fetch_timeout: float | None


def _observed(repo: Repo, target: _Target) -> Observed:
    return observe_delivery(repo, target.sha, target.onto, target.base, remote=target.remote, fetch_timeout=target.fetch_timeout)


def _answered(repo: Repo, target: _Target, pushed: PushResult) -> Outcome | None:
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
