from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from git_porcelain.api_results import Recorded, Sha
from git_porcelain.commit_message import with_trailers
from git_porcelain.errors import GitUnavailable

if TYPE_CHECKING:
    from collections.abc import Iterable

    from git_porcelain.api import Worktree

__all__ = ["Marked", "Unmoved", "mark_head"]


@dataclass(frozen=True)
class Marked:
    sha: Sha


@dataclass(frozen=True)
class Unmoved:
    pass


def mark_head(wt: Worktree, trailers: Iterable[tuple[str, str]], since: str | None) -> Marked | Unmoved:
    head = wt.repo.history(["HEAD"], limit=1)
    if not head or head[0].sha == since:
        return Unmoved()
    if wt.dirty().tracked:
        msg = "mark_head needs the index and tracked files equal to HEAD"
        raise ValueError(msg)
    entry = head[0]
    message = f"{entry.subject}\n\n{entry.body}" if entry.body.strip() else entry.subject
    marked = with_trailers(message, trailers)
    if marked == with_trailers(message, ()):
        return Marked(entry.sha)
    amended = wt.amend(marked)
    if not isinstance(amended, Recorded):
        msg = "git did not amend the commit at HEAD"
        raise GitUnavailable(msg)
    return Marked(amended.sha)
