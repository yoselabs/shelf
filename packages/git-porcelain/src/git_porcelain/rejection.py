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
    names: tuple[str, ...]


@dataclass(frozen=True)
class Satisfied:
    pass


@dataclass(frozen=True)
class Behind:
    tip: Sha


@dataclass(frozen=True)
class Ahead:
    tip: Sha


@dataclass(frozen=True)
class Diverged:
    tip: Sha


@dataclass(frozen=True)
class UnknownHere:
    tip: Sha


@dataclass(frozen=True)
class Policy:
    pass


Explanation = Collision | Satisfied | Behind | Ahead | Diverged | UnknownHere | Policy


def _parents(ref: str) -> list[str]:
    parts = ref.split("/")
    return ["/".join(parts[:depth]) for depth in range(3, len(parts))]


def remote_ref_collisions(repo: Repo, remote: str, ref: str) -> tuple[str, ...]:
    found = repo.ls_remote(remote, [f"{ref}/*", *_parents(ref)])
    return tuple(sorted(r.name for r in found if r.name != ref))


def ref_collisions(repo: Repo, ref: str) -> tuple[str, ...]:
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
