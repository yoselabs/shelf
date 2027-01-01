from __future__ import annotations

from dataclasses import dataclass, field
from subprocess import SubprocessError
from typing import TYPE_CHECKING, assert_never

from git_porcelain import RefMoved, RefUpdated, UpToDate

from any_land.bisect import first_failing

if TYPE_CHECKING:
    from pathlib import Path

    from git_porcelain import RealWorktree

    from any_land.journal import FeatureState, Sub
    from any_land.model import CheckResult, Event
    from any_land.work import Exempt, Work

__all__ = ["merge_round"]

_ATTEMPTS = 3
_HOOK_FAULTS = (ArithmeticError, AttributeError, LookupError, OSError, RuntimeError, SubprocessError, TypeError, ValueError)
_TRAILERS = "Feature: {feature}\nTask: {task}\nIntegrated-by: yose-integrate"


@dataclass(frozen=True)
class _Spared:
    names: frozenset[str]


@dataclass(frozen=True)
class _Refused:
    reason: str


def _ask(exempt: Exempt, args: tuple[Path, str, str, tuple[str, ...]]) -> _Spared | _Refused:
    try:
        spared = exempt(*args)
    except _HOOK_FAULTS as exc:
        return _Refused(f"the exempt hook raised {type(exc).__name__}: {exc}")
    if not isinstance(spared, frozenset):
        return _Refused(f"the exempt hook returned {type(spared).__name__}, not a frozenset of paths")
    names: frozenset[object] = spared
    if not all(isinstance(name, str) for name in names):
        return _Refused("the exempt hook returned names that are not paths")
    return _Spared(frozenset(str(name) for name in names))


@dataclass(frozen=True)
class _Merged:
    sub: Sub
    sha: str


@dataclass
class _Round:
    work: Work
    feature: str
    state: FeatureState
    now: float
    events: list[Event] = field(default_factory=list)
    flags: dict[int, tuple[str, ...]] = field(default_factory=dict)

    def emit(self, kind: str, **data: object) -> Event:
        event = self.work.emit(self.feature, kind, self.now, **data)
        self.events.append(event)
        return event

    def admit(self, tip: str) -> list[Sub]:
        ready: list[Sub] = []
        for sub in self.state.queue():
            if not sub.sync:
                held, flags = self.state.policy.holds(self._judged(tip, sub.head))
                if held:
                    self.emit("held", task=sub.task, head=sub.head, submission=sub.seq, reasons=list(held))
                    self.state.outcome[sub.seq] = "held"
                    continue
                self.flags[sub.seq] = flags
            ready.append(sub)
        return ready

    def _judged(self, tip: str, head: str) -> tuple[str, ...]:
        base = self.work.repo.merge_base(tip, head)
        if base is None:
            return ("(no common history)",)
        out = self.work.repo.run(self.work.clone, "diff", "--name-only", "--no-renames", "-z", str(base), head).out
        paths = tuple(name for name in out.split("\0") if name)
        if self.work.exempt is None:
            return paths
        answer = _ask(self.work.exempt, (self.work.clone, str(base), head, paths))
        if isinstance(answer, _Refused):
            self.emit("exempt_ignored", head=head, reason=answer.reason)
            return paths
        return tuple(name for name in paths if name not in answer.names)

    def merge_all(self, wt: RealWorktree, tip: str, subs: list[Sub]) -> list[_Merged]:
        wt.reset(tip, mode="hard")
        chain: list[_Merged] = []
        for sub in subs:
            started = wt.start_merge(sub.head)
            here = chain[-1].sha if chain else tip
            if isinstance(started, UpToDate):
                self.emit(_kind(sub, "merged"), task=sub.task, head=sub.head, submission=sub.seq, noop=True, merge_sha=here)
            elif started.conflicts:
                candidate = self._commit_markers(wt, sub)
                self.emit(
                    _kind(sub, "conflict"),
                    task=sub.task,
                    head=sub.head,
                    submission=sub.seq,
                    files=list(started.conflicts),
                    candidate=candidate,
                )
                wt.reset(here, mode="hard")
            else:
                message = f"Merge {sub.task} into {self.feature}\n\n" + _TRAILERS.format(feature=self.feature, task=sub.task)
                chain.append(_Merged(sub, str(wt.finish_merge(message))))
        return chain

    def _commit_markers(self, wt: RealWorktree, sub: Sub) -> str:
        repo = self.work.repo
        repo.run(wt.path, "add", "-A")
        text = f"Candidate: {sub.task} onto {self.feature} with conflict markers\n\n" + _TRAILERS.format(
            feature=self.feature, task=sub.task
        )
        repo.run(wt.path, "commit", "-q", "--no-verify", "-m", text)
        sha = repo.run(wt.path, "rev-parse", "HEAD").out.strip()
        self.set_candidate(sub.task, sha)
        return sha

    def set_candidate(self, task: str, sha: str) -> None:
        self.work.repo.run(self.work.clone, "update-ref", self.work.candidate_ref(self.feature, task), sha)

    def quick(self, wt: RealWorktree, rev: str, only: tuple[str, ...] = ()) -> CheckResult:
        wt.reset(rev, mode="hard")
        return self.work.check(wt, self.state, "quick", only)

    def flaky(self, wt: RealWorktree, rev: str, result: CheckResult) -> bool:
        if not self.quick(wt, rev, result.failed).ok:
            return False
        self.emit("flaky", tests=list(result.failed), tier="quick")
        return True

    def green(self, wt: RealWorktree, tip: str, subs: list[Sub]) -> list[_Merged]:
        chain = self.merge_all(wt, tip, subs)
        while chain:
            whole = self.quick(wt, chain[-1].sha)
            if whole.ok or self.flaky(wt, chain[-1].sha, whole):
                return chain
            low, report = self._first_bad(wt, chain, whole)
            if low == 0 and not self.quick(wt, tip).ok:
                self.emit(
                    "tip_red", tip=tip, submissions=[sub.seq for sub in subs], report_ref=self.work.report(self.feature, "tip", report)
                )
                return []
            culprit = chain[low]
            self.set_candidate(culprit.sub.task, culprit.sha)
            ref = self.work.report(self.feature, culprit.sub.task, report)
            self.emit(
                "red",
                task=culprit.sub.task,
                head=culprit.sub.head,
                submission=culprit.sub.seq,
                tier="quick",
                candidate=culprit.sha,
                report_ref=ref,
            )
            self.state.outcome[culprit.sub.seq] = "red"
            chain = self.merge_all(wt, tip, [m.sub for i, m in enumerate(chain) if i != low])
        return []

    def _first_bad(self, wt: RealWorktree, chain: list[_Merged], whole: CheckResult) -> tuple[int, CheckResult]:
        reports = {len(chain) - 1: whole}

        def fails(index: int) -> bool:
            result = self.quick(wt, chain[index].sha)
            if not result.ok:
                reports[index] = result
            return not result.ok

        low = first_failing(len(chain), fails)
        return low, reports[low]

    def move(self, tip: str, chain: list[_Merged]) -> bool:
        end = chain[-1].sha
        match self.work.repo.update_ref(self.work.branch(self.feature), end, expected=tip):
            case RefUpdated():
                pass
            case RefMoved():
                return False
            case other:
                assert_never(other)
        for merged in chain:
            self.emit(
                _kind(merged.sub, "merged"),
                task=merged.sub.task,
                head=merged.sub.head,
                submission=merged.sub.seq,
                merge_sha=merged.sha,
                tip=end,
                flags=list(self.flags.get(merged.sub.seq, ())),
            )
            self.state.outcome[merged.sub.seq] = "merged"
        if self.state.policy.one_tier:
            self.emit("full_green", tip=end, tree=self.work.tree(end), via="quick")
        return True


def _kind(sub: Sub, kind: str) -> str:
    if not sub.sync:
        return kind
    return {"merged": "synced", "conflict": "sync_conflict"}.get(kind, kind)


def merge_round(work: Work, feature: str, state: FeatureState, now: float) -> list[Event]:
    this = _Round(work, feature, state, now)
    for _ in range(_ATTEMPTS):
        tip = work.tip(feature)
        ready = this.admit(tip)
        if not ready:
            break
        wt = work.worktree(feature, tip)
        try:
            chain = this.green(wt, tip, ready)
            if not chain or this.move(tip, chain):
                break
        finally:
            work.discard(feature)
    return this.events
