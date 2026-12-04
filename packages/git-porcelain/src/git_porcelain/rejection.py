"""Why a push to a branch was refused, from what the remote shows now, and which refs cannot exist beside a branch.

``explain_rejection`` reads the remote once (``ls_remote`` of the branch, its descendants and its parents) and compares the tip with
the commit that was pushed by ancestry: it reads the FETCH side, which a ``pushurl`` or ``pushInsteadOf`` may make another repository
than the push target, so it names a cause and never proves a delivery. ``Policy`` is what is left when nothing visible explains it.

A ref name collides with a branch beside it: ``refs/heads/a/b`` cannot exist next to ``refs/heads/a`` (a file where a folder is
needed) or below ``refs/heads/a/b/c``; on a case-insensitive file system two names that differ in case collide too.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from git_porcelain.errors import GitReadFailure, MissingRevision

if TYPE_CHECKING:
    from git_porcelain.api import Repo
    from git_porcelain.api_results import Sha

__all__ = [
    "Ahead",
    "Behind",
    "Collision",
    "Diverged",
    "Explanation",
    "Policy",
    "Satisfied",
    "UnknownHere",
    "explain_rejection",
    "ref_collisions",
    "remote_ref_collisions",
]


@dataclass(frozen=True)
class Collision:
    """Refs the remote holds that cannot exist beside the branch."""

    names: tuple[str, ...]


@dataclass(frozen=True)
class Satisfied:
    """The remote branch already holds exactly the commit: the push has nothing left to do."""


@dataclass(frozen=True)
class Behind:
    """The remote tip is an ancestor of the commit: it moved while the push ran; push again."""

    tip: Sha


@dataclass(frozen=True)
class Ahead:
    """The remote tip contains the commit and more."""

    tip: Sha


@dataclass(frozen=True)
class Diverged:
    """Neither the remote tip nor the commit contains the other."""

    tip: Sha


@dataclass(frozen=True)
class UnknownHere:
    """The remote tip is not in this repository: fetch the branch to compare."""

    tip: Sha


@dataclass(frozen=True)
class Policy:
    """Nothing visible explains the refusal: the remote's own policy."""


Explanation = Collision | Satisfied | Behind | Ahead | Diverged | UnknownHere | Policy


def _parents(ref: str) -> list[str]:
    """Every proper prefix of ``ref`` that is itself a ref name (at least ``refs/<kind>/<name>``)."""
    parts = ref.split("/")
    return ["/".join(parts[:depth]) for depth in range(3, len(parts))]


def remote_ref_collisions(repo: Repo, remote: str, ref: str) -> tuple[str, ...]:
    """The refs ``remote`` holds that cannot exist beside ``ref`` (full name): any below it, any of its parents. One ``ls_remote``."""
    found = repo.ls_remote(remote, [f"{ref}/*", *_parents(ref)])
    return tuple(sorted(r.name for r in found if r.name != ref))


def ref_collisions(repo: Repo, ref: str) -> tuple[str, ...]:
    """The local refs that cannot exist beside ``ref`` (full name): any below it, any of its parents, and any other ref whose name
    equals it ignoring case (a case-insensitive file system holds one)."""
    parents = set(_parents(ref))
    kind = "/".join(ref.split("/")[:2]) + "/"
    twin = ref.casefold()
    return tuple(
        sorted(
            e.name
            for e in repo.refs([kind])
            if e.name != ref and (e.name in parents or e.name.startswith(f"{ref}/") or e.name.casefold() == twin)
        )
    )


def explain_rejection(repo: Repo, remote: str, ref: str, sha: str) -> Explanation:
    """After ``remote`` refused a push of ``sha`` to ``ref`` (full name): the first of a ref name collision, the remote already
    holding ``sha``, the remote tip behind, ahead of or diverged from ``sha``, a tip this repository lacks, or ``Policy``."""
    found = repo.ls_remote(remote, [ref, f"{ref}/*", *_parents(ref)])
    if clash := tuple(sorted(r.name for r in found if r.name != ref)):
        return Collision(clash)
    tip = next((r.oid for r in found if r.name == ref), None)
    if tip is None:
        return Policy()
    if tip == sha:
        return Satisfied()
    try:
        if repo.is_ancestor(sha, tip):
            return Ahead(tip)
        return Behind(tip) if repo.is_ancestor(tip, sha) else Diverged(tip)
    except (MissingRevision, GitReadFailure):
        return UnknownHere(tip)
