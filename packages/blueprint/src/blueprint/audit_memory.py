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
    version: int
    subs: list[Sub]
    seen: reads.Seen
    notices: tuple[str, ...]
    used: frozenset[tuple[str, str]]


@dataclass
class Answers:
    learned: dict[str, Learned] = field(default_factory=dict)
    profile: Profile | None = None
    written: frozenset[str] | None = None
    reused: int = 0
    judged: int = 0

    def rewind(self, written: Collection[str]) -> None:
        self.written = frozenset(written)
        self.reused = self.judged = 0

    def begin(self, profile: Profile) -> None:
        if self.written is not None and (profile != self.profile or STATE_FILE in self.written):
            self.learned.clear()
        self.profile = profile

    def _reusable(self, chk: Check) -> Learned | None:
        known = self.learned.get(chk.id)
        if self.written is None or known is None or known.version != chk.version or known.seen.touched_by(self.written):
            return None
        return known

    def judging(self, judge: Callable[[Check, Context], list[Sub]]) -> Callable[[Check, Context], list[Sub]]:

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
