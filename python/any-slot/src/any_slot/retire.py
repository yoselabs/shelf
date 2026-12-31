from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from any_slot.errors import BrokenLimitError, PoolUnstableError
from any_slot.tree import slot_names

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    from any_lease import Leases

    from any_slot.evidence import Evidence
    from any_slot.git import Git
    from any_slot.store import Store
    from any_slot.tree import Tree
    from any_slot.writers import Writers

__all__ = ["RetireRules", "Retirer"]


@dataclass(frozen=True, slots=True)
class RetireRules:
    repo: Path
    root: Path
    max_broken: int
    breaker_limit: int
    breaker_window_s: float
    wait_s: float
    clock: Callable[[], float]
    point: Callable[[str], None]


@dataclass(frozen=True, slots=True)
class Parts:
    git: Git
    tree: Tree
    store: Store
    evidence: Evidence
    writers: Writers
    leases: Leases


class Retirer:
    def __init__(self, parts: Parts, rules: RetireRules) -> None:
        self._parts = parts
        self._rules = rules
        self._broken = rules.root / ".broken"

    def guard(self) -> None:
        rules = self._rules
        now = rules.clock()
        recent = [stamp for stamp in self._parts.store.retired() if now - stamp < rules.breaker_window_s]
        if len(recent) >= rules.breaker_limit:
            raise PoolUnstableError(len(recent), rules.breaker_window_s)

    def retire(self, name: str, why: str) -> None:
        rules, parts = self._rules, self._parts
        self.guard()
        path = rules.root / name
        parts.writers.stop(path)
        with parts.leases.acquire("pool", 1, timeout=rules.wait_s):
            self._make_room()
            self._broken.mkdir(parents=True, exist_ok=True)
            parts.git.run(rules.repo, "worktree", "move", str(path), str(self._broken / name))
            rules.point("retire.moved")
        parts.evidence.update(name, why=why, owner="")
        parts.store.add_retired(rules.clock())

    def _make_room(self) -> None:
        parts = self._parts
        kept = slot_names(self._broken)
        while len(kept) >= self._rules.max_broken:
            for name in kept:
                if not parts.tree.files(self._broken / name):
                    parts.git.run(self._rules.repo, "worktree", "remove", "--force", str(self._broken / name))
                    parts.evidence.clear(name)
                    break
            else:
                raise BrokenLimitError(kept)
            kept = slot_names(self._broken)
