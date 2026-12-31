from __future__ import annotations

import shutil
from dataclasses import dataclass
from typing import TYPE_CHECKING

from any_land.journal import check_name
from any_land.model import CheckJob, CheckResult, Event, Tier

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    from git_porcelain import RealRepo, RealWorktree

    from any_land.journal import FeatureLog
    from any_land.model import Checks
    from any_land.policy import Policy

__all__ = ["Work"]


@dataclass
class Work:
    root: Path
    clone: Path
    repo: RealRepo
    checks: Checks
    journal: FeatureLog
    clock: Callable[[], float]

    def branch(self, feature: str) -> str:
        return f"refs/heads/yose/feature/{feature}"

    def candidate_ref(self, feature: str, task: str) -> str:
        return f"refs/yose/integrate/{feature}/{_slug(task)}/candidate"

    def now(self) -> float:
        return self.clock()

    def tip(self, feature: str) -> str:
        return str(self.repo.commit(self.branch(feature)))

    def tree(self, rev: str) -> str:
        return self.repo.run(self.clone, "rev-parse", f"{rev}^{{tree}}").out.strip()

    def emit(self, feature: str, kind: str, now: float, **data: object) -> Event:
        return self.journal.append(feature, kind, now, data)

    def worktree(self, feature: str, rev: str) -> RealWorktree:
        check_name(feature)
        path = self.root / "wt" / feature
        self.discard(feature)
        path.parent.mkdir(parents=True, exist_ok=True)
        return self.repo.add_worktree(path, rev)

    def discard(self, feature: str) -> None:
        check_name(feature)
        shutil.rmtree(self.root / "wt" / feature, ignore_errors=True)
        self.repo.prune_worktrees()

    def check(self, wt: RealWorktree, policy: Policy, tier: Tier, only: tuple[str, ...] = ()) -> CheckResult:
        argv = policy.quick_argv() if tier == "quick" else policy.full
        return self.checks.run(CheckJob(wt.path, tier, argv, only))

    def report(self, feature: str, label: str, result: CheckResult) -> str:
        folder = self.root / "reports" / feature
        folder.mkdir(parents=True, exist_ok=True)
        name = f"{self.clock():.3f}-{_slug(label)}.txt"
        (folder / name).write_text(result.report, encoding="utf-8")
        return f"reports/{feature}/{name}"


def _slug(text: str) -> str:
    return "".join(c if c.isalnum() or c in "._-" else "-" for c in text).strip("-") or "x"
