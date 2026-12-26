from __future__ import annotations

from typing import TYPE_CHECKING

from git_porcelain.errors import GitReadFailure, MissingRevision
from git_porcelain.rejection_results import Ahead, Behind, Collision, Diverged, Explanation, Policy, Satisfied, UnknownHere

if TYPE_CHECKING:
    from git_porcelain.api import Repo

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
