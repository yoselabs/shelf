from __future__ import annotations

import re
import shutil
import tempfile
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING

from any_land.journal import check_name
from any_land.model import CheckJob, CheckResult, Event, Tier

if TYPE_CHECKING:
    from collections.abc import Callable, Generator

    from git_porcelain import RealRepo, RealWorktree

    from any_land.journal import FeatureLog, FeatureState
    from any_land.model import Checks

__all__ = ["Exempt", "Work"]

type Exempt = Callable[[Path, str, str, tuple[str, ...]], object]


@dataclass
class Work:
    root: Path
    clone: Path
    repo: RealRepo
    checks: Checks
    journal: FeatureLog
    clock: Callable[[], float]
    trees: dict[str, str] = field(default_factory=dict)
    exempt: Exempt | None = None

    def branch(self, feature: str) -> str:
        return f"refs/heads/yose/feature/{feature}"

    def candidate_ref(self, feature: str, task: str) -> str:
        return f"refs/yose/integrate/{feature}/{_slug(task)}/candidate"

    def now(self) -> float:
        return self.clock()

    def tip(self, feature: str) -> str:
        return str(self.repo.commit(self.branch(feature)))

    def tree(self, rev: str) -> str:
        if rev in self.trees:
            return self.trees[rev]
        found = self.repo.run(self.clone, "rev-parse", f"{rev}^{{tree}}").out.strip()
        if _FULL_SHA.fullmatch(rev):
            self.trees[rev] = found
        return found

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

    def check(self, wt: RealWorktree, state: FeatureState, tier: Tier, only: tuple[str, ...] = ()) -> CheckResult:
        argv = state.policy.quick_argv() if tier == "quick" else state.policy.full
        feature = wt.path.name
        sha = self.repo.run(wt.path, "rev-parse", "HEAD").out.strip()
        with self.isolated(feature, sha, state.base_branch) as path:
            return self.checks.run(CheckJob(path, tier, argv, only))

    @contextmanager
    def isolated(self, feature: str, sha: str, base_branch: str) -> Generator[Path]:
        parent = self.root / "check"
        parent.mkdir(parents=True, exist_ok=True)
        path = Path(tempfile.mkdtemp(prefix=f"{feature}-", dir=parent))
        try:
            ref = f"refs/yose/check/{feature}"
            self.repo.run(self.clone, "update-ref", ref, sha)
            self.repo.run(path, "init", "-q")
            specs = [f"+{ref}:refs/yose/tip", f"+refs/yose/base/{feature}:refs/heads/{base_branch}"]
            self.repo.run(path, "fetch", "-q", "--no-tags", str(self.clone), *specs)
            self.repo.run(path, "checkout", "-q", "--detach", "refs/yose/tip")
            yield path
        finally:
            shutil.rmtree(path, ignore_errors=True)

    def report(self, feature: str, label: str, result: CheckResult) -> str:
        folder = self.root / "reports" / feature
        folder.mkdir(parents=True, exist_ok=True)
        name = f"{self.clock():.3f}-{_slug(label)}.txt"
        (folder / name).write_text(result.report, encoding="utf-8")
        return f"reports/{feature}/{name}"


_FULL_SHA = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")


def _slug(text: str) -> str:
    return "".join(c if c.isalnum() or c in "._-" else "-" for c in text).strip("-") or "x"
