from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from git_porcelain import Identity, RealRepo

from any_land.integrator import Integrator
from any_land.model import CheckJob, CheckResult

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping
    from pathlib import Path

    from any_land.model import Event, Receipt

__all__ = ["ME", "POLICY", "Clock", "RuleChecks", "World", "head_of", "make_world", "read"]


def _no_head(_path: Path) -> str:
    return ""


def _no_head(_path: Path) -> str:
    return ""


@dataclass
class RuleChecks:
    rules: dict[str, Callable[[Path], tuple[str, ...]]] = field(default_factory=dict)
    calls: list[tuple[str, tuple[str, ...], str]] = field(default_factory=list)
    head: Callable[[Path], str] = field(default=_no_head)

    def run(self, job: CheckJob, /) -> CheckResult:
        self.calls.append((job.tier, job.only, self.head(job.path)))
        rule = self.rules.get(job.tier)
        failing = rule(job.path) if rule else ()
        if job.only:
            failing = tuple(test for test in failing if test in job.only)
        return CheckResult(ok=not failing, report="\n".join(f"FAILED {test}" for test in failing), failed=failing)

    def count(self, tier: str) -> int:
        return sum(1 for call in self.calls if call[0] == tier)


POLICY = b'enabled = true\nquick = ["quick"]\nfull = ["full"]\nfull_interval_s = 1800\nask = ["secrets/*"]\ntests = ["tests/*"]\n'
ME = Identity("Tester", "tester@example.invalid")


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


@dataclass
class World:
    root: Path
    source: RealRepo
    checks: RuleChecks
    clock: Clock
    integrator: Integrator
    origin: Path
    made: dict[str, str] = field(default_factory=dict)

    def git(self, *args: str) -> str:
        return self.source.run(self.root / "src", *args).out.strip()

    def task(self, name: str, files: dict[str, str], *, base: str = "main") -> str:
        work = self.root / "task" / name
        if work.exists():
            self.source.discard_worktree(work)
        work.parent.mkdir(parents=True, exist_ok=True)
        self.git("worktree", "add", "-q", "--detach", str(work), base)
        for path, text in files.items():
            target = work / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(text, encoding="utf-8")
        self.source.run(work, "add", "-A")
        self.source.run(work, "commit", "-q", "-m", f"work {name}")
        sha = self.source.run(work, "rev-parse", "HEAD").out.strip()
        self.source.discard_worktree(work)
        self.made[name] = sha
        return sha

    def submit(self, feature: str, name: str, sha: str, n: int = 1) -> Receipt:
        ref = f"refs/yose/submit/{feature}/{name}/{n}"
        self.git("update-ref", ref, sha)
        return self.integrator.submit(feature, name, sha, self.git("rev-parse", "main"), ref)

    def main_commit(self, files: dict[str, str]) -> str:
        sha = self.agent_main_commit(files)
        self.source.run(self.origin, "fetch", "-q", str(self.root / "src"), sha)
        self.source.run(self.origin, "update-ref", "refs/heads/main", sha)
        return sha

    def agent_main_commit(self, files: dict[str, str]) -> str:
        sha = self.task("main-" + str(len(self.made)), files)
        self.git("update-ref", "refs/heads/main", sha)
        return sha

    def open(self, feature: str) -> Event:
        return self.integrator.open_feature(feature, str(self.origin))

    def tip(self, feature: str) -> str:
        return self.integrator.status(feature).tip

    def show(self, rev: str, path: str) -> str | None:
        data = self.integrator.git.read_regular(rev, path)
        return None if data is None else data.decode()

    def kinds(self, feature: str) -> list[str]:
        return [event.kind for event in self.integrator.events(feature)]


def read(path: Path, name: str) -> str:
    target = path / name
    return target.read_text(encoding="utf-8") if target.exists() else ""


def head_of(repo: RealRepo) -> Callable[[Path], str]:
    def head(path: Path) -> str:
        return repo.run(path, "rev-parse", "HEAD").out.strip()

    return head


def make_world(root: Path, env: Mapping[str, str], *, policy: bytes = POLICY, checks: RuleChecks | None = None) -> World:
    src = root / "src"
    src.mkdir(parents=True)
    repo = RealRepo(src, ambient=env, identity=ME)
    repo.run(src, "init", "-q", "-b", "main")
    (src / ".config").mkdir()
    (src / ".config" / "yose-integrate.toml").write_bytes(policy)
    (src / "app.txt").write_text("one\n", encoding="utf-8")
    repo.run(src, "add", "-A")
    repo.run(src, "commit", "-q", "-m", "start")
    origin = root / "origin.git"
    repo.run(src, "clone", "-q", "--bare", str(src), str(origin))
    rules = checks or RuleChecks()
    clock = Clock()
    integrator = Integrator(root / "int", src, rules, ambient=env, identity=ME)
    integrator.set_clock(clock)
    rules.head = head_of(integrator.git)
    return World(root, repo, rules, clock, integrator, origin)
