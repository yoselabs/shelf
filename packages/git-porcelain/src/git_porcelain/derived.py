"""The operations of the ``Repo`` and ``Worktree`` protocols that are rules over other operations, written once.

``RealRepo`` / ``FakeRepo`` inherit ``DerivedRepo`` and ``RealWorktree`` / ``FakeWorktree`` inherit ``DerivedWorktree``: each rule
here uses only the protocol surface (``ls_remote``, ``fetch``, ``refs``, ``is_ancestor``, ``push``, ``history``, ``amend``), so the
real and the fake implementation cannot disagree about it; the contract suite proves the primitives agree.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from git_porcelain import delivery, head_mark, rejection

if TYPE_CHECKING:
    from collections.abc import Iterable

    from git_porcelain.api import Repo, Worktree
    from git_porcelain.delivery import Observed, Outcome
    from git_porcelain.head_mark import Marked, Unmoved
    from git_porcelain.rejection import Explanation

__all__ = ["DerivedRepo", "DerivedWorktree"]


class DerivedRepo:
    """``observe_delivery``, ``explain_rejection``, ``ref_collisions`` and ``remote_ref_collisions`` over the rest of ``Repo``."""

    def observe_delivery(
        self: Repo, sha: str, onto: str, base: str | None, *, remote: str = "origin", fetch_timeout: float | None = None
    ) -> Observed:
        return delivery.observe_delivery(self, sha, onto, base, remote=remote, fetch_timeout=fetch_timeout)

    def explain_rejection(self: Repo, remote: str, ref: str, sha: str) -> Explanation:
        return rejection.explain_rejection(self, remote, ref, sha)

    def ref_collisions(self: Repo, ref: str) -> tuple[str, ...]:
        return rejection.ref_collisions(self, ref)

    def remote_ref_collisions(self: Repo, remote: str, ref: str) -> tuple[str, ...]:
        return rejection.remote_ref_collisions(self, remote, ref)


class DerivedWorktree:
    """``deliver`` and ``mark_head`` over the rest of ``Worktree``."""

    def deliver(
        self: Worktree, sha: str, onto: str, base: str | None, *, remote: str = "origin", fetch_timeout: float | None = None
    ) -> Outcome:
        return delivery.deliver(self, sha, onto, base, remote=remote, fetch_timeout=fetch_timeout)

    def mark_head(self: Worktree, trailers: Iterable[tuple[str, str]], since: str | None) -> Marked | Unmoved:
        return head_mark.mark_head(self, trailers, since)
