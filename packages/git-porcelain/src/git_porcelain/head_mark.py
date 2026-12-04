"""Platform delivery of a checkout's boundary commit: the agent checkpoints, the platform marks.

``mark_head`` amends, in place, the commit sitting at HEAD with trailers the platform composed (see ``commit_message``): never a new
commit, never any commit but HEAD, never when HEAD did not move since ``since`` (a turn that produced no commit has none invented: the
caller records that honestly). The tree is not touched: the index and the tracked files must already equal HEAD (the caller's gate
proved a clean tree), else ``ValueError``. Hooks are not run: they passed when the author committed the same tree. The message is
read as git's subject and body, so a first paragraph that wrapped over several lines becomes one line.
"""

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
    """HEAD is ``sha``, which carries the trailers (a commit that already carried them is returned as it is)."""

    sha: Sha


@dataclass(frozen=True)
class Unmoved:
    """HEAD is ``since``, or there is no commit: nothing was amended."""


def mark_head(wt: Worktree, trailers: Iterable[tuple[str, str]], since: str | None) -> Marked | Unmoved:
    """Amend HEAD with ``trailers`` unless it is ``since`` (the HEAD read before the author worked; None: unborn then)."""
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
