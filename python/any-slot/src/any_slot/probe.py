from __future__ import annotations

import shutil
from dataclasses import dataclass
from typing import TYPE_CHECKING

from any_slot.model import ProbeResult
from any_slot.store import Verdict

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    from any_lease import Leases

    from any_slot.git import Git
    from any_slot.model import Preparer
    from any_slot.store import Store

__all__ = ["ProbePlace", "Prober"]

_TTL_S = 600.0


@dataclass(frozen=True, slots=True)
class ProbePlace:
    repo: Path
    work: Path
    wait_s: float
    clock: Callable[[], float]


class Prober:
    def __init__(self, git: Git, preparer: Preparer, store: Store, leases: Leases, place: ProbePlace) -> None:
        self._git = git
        self._preparer = preparer
        self._store = store
        self._leases = leases
        self._place = place

    def probe(self, at: str) -> ProbeResult:
        place = self._place
        commit = self._git.out(place.repo, "rev-parse", f"{at}^{{commit}}").strip()
        cached = self._store.verdict(commit)
        if cached is not None and place.clock() - cached.at < _TTL_S:
            return ProbeResult(cached.ok, cached.step, cached.output, 0.0, 0.0)
        with self._leases.acquire("probe", 1, timeout=place.wait_s):
            scratch = place.work / commit[:12]
            shutil.rmtree(scratch, ignore_errors=True)
            scratch.parent.mkdir(parents=True, exist_ok=True)
            self._git.run(place.repo, "worktree", "add", "-q", "--detach", str(scratch), commit)
            try:
                result = self._measure(scratch)
            finally:
                self._git.run(place.repo, "worktree", "remove", "--force", str(scratch), check=False)
                shutil.rmtree(scratch, ignore_errors=True)
        self._store.add_verdict(commit, Verdict(place.clock(), result.ok, result.step, result.output))
        return result

    def _measure(self, scratch: Path) -> ProbeResult:
        clock = self._place.clock
        began = clock()
        made = self._preparer.prepare(scratch)
        middle = clock()
        if not made.ok:
            return ProbeResult(ok=False, step="prepare", output=made.output, prepare_s=middle - began, ready_s=0.0)
        outcome = self._preparer.ready(scratch)
        return ProbeResult(outcome.ok, "ready", outcome.output, middle - began, clock() - middle)
