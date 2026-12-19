"""What a run learned about each check, so the next run on the same tree plus a few written files judges only what those files touch.

The plan judges a copy of the repo with the plan's writes in, then writes the fixes of the failing rows and judges again. Most
checks read none of the files that last step wrote: their rows, notices and used overrides carry over (shelf-nbmm.151).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from blueprint import reads

if TYPE_CHECKING:
    from collections.abc import Callable, Collection

    from blueprint.model import Check, Context, Sub
    from blueprint.profile import Profile

STATE_FILE = ".config/blueprint.toml"


@dataclass(frozen=True)
class Learned:
    """One check's answer, and what it looked at to give it."""

    version: int
    subs: list[Sub]
    seen: reads.Seen
    notices: tuple[str, ...]
    used: frozenset[tuple[str, str]]


@dataclass
class Answers:
    """The answers of one run, kept for the next. `rewind` says which files were written in between."""

    learned: dict[str, Learned] = field(default_factory=dict)
    profile: Profile | None = None
    written: frozenset[str] | None = None
    reused: int = 0
    judged: int = 0

    def rewind(self, written: Collection[str]) -> None:
        """The next run judges the same tree with `written` (repo-relative paths) changed: keep what it cannot change."""
        self.written = frozenset(written)
        self.reused = self.judged = 0

    def begin(self, profile: Profile) -> None:
        """The profile of the run starting: a changed profile (another stack found) or state file voids every answer."""
        if self.written is not None and (profile != self.profile or STATE_FILE in self.written):
            self.learned.clear()
        self.profile = profile

    def _reusable(self, chk: Check) -> Learned | None:
        known = self.learned.get(chk.id)
        if self.written is None or known is None or known.version != chk.version or known.seen.touched_by(self.written):
            return None
        return known

    def judging(self, judge: Callable[[Check, Context], list[Sub]]) -> Callable[[Check, Context], list[Sub]]:
        """`judge`, answering from memory a check this run's written files do not touch, and remembering every answer."""

        def remembered(chk: Check, ctx: Context) -> list[Sub]:
            if (known := self._reusable(chk)) is not None:
                self.reused += 1
                ctx.notices.extend(known.notices)
                ctx.used_overrides |= known.used
                return known.subs
            self.judged += 1
            notices, used = len(ctx.notices), set(ctx.used_overrides)
            with reads.watching() as seen:
                subs = judge(chk, ctx)
            self.learned[chk.id] = Learned(chk.version, subs, seen, tuple(ctx.notices[notices:]), frozenset(ctx.used_overrides - used))
            return subs

        return remembered
