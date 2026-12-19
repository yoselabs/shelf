"""What one check looked at in the repo, so a later run can tell whether files written since could change its answer (shelf-nbmm.151).

A check reads through `Context` (`read`, `path`) or asks the whole tree (`repo`, `run`, `git`, `walk`). The first kind is noted by
the file asked for; the second marks the check as reading everything. A file the plan wrote that none of a check's notes touch
leaves that check's rows as they were: the next run takes them instead of judging again.
"""

from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Collection, Generator


@dataclass
class Seen:
    """The files a check asked for by name; `everything` once it asked the tree itself."""

    files: set[str] = field(default_factory=set)
    everything: bool = False

    def touched_by(self, written: Collection[str]) -> bool:
        """Whether a file in `written` is, or lies under, something this check looked at."""
        if self.everything:
            return True
        return any(w == f or w.startswith(f.rstrip("/") + "/") for f in self.files for w in written)


_NOW: ContextVar[Seen | None] = ContextVar("blueprint_reads", default=None)


@contextmanager
def watching() -> Generator[Seen]:
    """Inside, every read through the repo's context is noted on the yielded `Seen`."""
    seen = Seen()
    token = _NOW.set(seen)
    try:
        yield seen
    finally:
        _NOW.reset(token)


def file(rel: str) -> None:
    """Note that the running check looked at `rel` (a file, or a folder: everything under it)."""
    seen = _NOW.get()
    if seen is None:
        return
    if rel in {"", "."}:
        seen.everything = True
    else:
        seen.files.add(rel)


def everything() -> None:
    """Note that the running check asked the whole tree."""
    seen = _NOW.get()
    if seen is not None:
        seen.everything = True
