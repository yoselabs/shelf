from __future__ import annotations

import time
from typing import TYPE_CHECKING, assert_never

import process_lock
from git_porcelain import GitError, MissingRevision, RealRepo, RefMoved, RefUpdated, hardened_env

from any_land import policy as policy_module
from any_land.fullcheck import full_check
from any_land.journal import SYNC, FeatureLog, FeatureState, fold
from any_land.model import (
    Event,
    FeatureClosedError,
    FullGreen,
    NotEnabledError,
    Receipt,
    ReservedTaskError,
    RoundBusyError,
    SourceUnreadableError,
    Status,
    UnknownCommitError,
    UnknownFeatureError,
)
from any_land.revert import revert_task
from any_land.rounds import merge_round
from any_land.work import Work

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping, Sequence
    from pathlib import Path

    from git_porcelain import Identity

    from any_land.model import Checks
    from any_land.work import Exempt

__all__ = ["Integrator"]


def _base_ref(feature: str) -> str:
    return f"refs/yose/base/{feature}"


_SUBMIT = "+refs/yose/submit/*:refs/yose/submit/*"


class Integrator:
    def __init__(
        self,
        root: Path,
        source: Path,
        checks: Checks,
        *,
        ambient: Mapping[str, str],
        identity: Identity,
    ) -> None:
        self.root = root
        self.source = source
        clone = root / "clone"
        clone.mkdir(parents=True, exist_ok=True)
        repo = RealRepo(clone, ambient={**ambient, **hardened_env(ambient)}, identity=identity)
        if not (clone / "HEAD").exists():
            repo.run(clone, "init", "--bare", "-q")
        self.work = Work(root, clone, repo, checks, FeatureLog(root), time.time)

    def set_exempt(self, exempt: Exempt | None) -> None:
        self.work.exempt = exempt

    def set_clock(self, clock: Callable[[], float]) -> None:
        self.work.clock = clock

    def open_feature(self, feature: str, base_from: str, base_branch: str = "main") -> Event:
        work = self.work
        existing = fold(work.journal.read(feature))
        if existing.opened:
            return work.journal.read(feature)[0]
        base = self._fetch_base(feature, base_from, base_branch)
        found = policy_module.parse(work.repo.read_regular(base, policy_module.POLICY_PATH))
        if not found.enabled:
            msg = f"{policy_module.POLICY_PATH} at {base[:12]} does not enable integration"
            raise NotEnabledError(msg)
        match work.repo.update_ref(work.branch(feature), base, expected=None):
            case RefUpdated():
                pass
            case RefMoved():
                msg = f"the branch for {feature} already exists"
                raise FeatureClosedError(msg)
            case other:
                assert_never(other)
        return work.emit(feature, "opened", work.now(), base=base, base_from=base_from, base_branch=base_branch, policy=found.as_data())

    def submit(self, feature: str, task: str, head: str, started_from: str, ref: str) -> Receipt:
        work = self.work
        state = self._state(feature)
        if task.startswith("@"):
            msg = f"task names starting with @ are reserved: {task!r}"
            raise ReservedTaskError(msg)
        if state.closed:
            msg = f"{feature} is closed"
            raise FeatureClosedError(msg)
        self._fetch_submissions()
        try:
            work.repo.commit(head)
        except MissingRevision as exc:
            msg = f"{head[:12]} did not arrive with {ref}"
            raise UnknownCommitError(msg) from exc
        for sub in state.subs.values():
            if sub.task == task and sub.head == head and (sub.seq not in state.outcome or state.outcome[sub.seq] in {"merged", "synced"}):
                return Receipt(feature, task, sub.seq)
        now = work.now()
        for sub in state.queue():
            if sub.task == task:
                work.emit(feature, "superseded", now, task=task, submission=sub.seq)
        event = work.emit(feature, "submitted", now, task=task, head=head, started_from=started_from, ref=ref)
        return Receipt(feature, task, event.seq)

    def pause(self, feature: str) -> None:
        self._state(feature)
        self.work.emit(feature, "paused", self.work.now())

    def resume(self, feature: str) -> None:
        self._state(feature)
        self.work.emit(feature, "resumed", self.work.now())

    def close_feature(self, feature: str) -> None:
        work = self.work
        state = self._state(feature)
        if state.closed:
            return
        for entry in work.repo.refs([f"refs/yose/integrate/{feature}/"]):
            work.repo.run(work.clone, "update-ref", "-d", entry.name, str(entry.sha))
        work.emit(feature, "closed", work.now(), tip=work.tip(feature))

    def step(self, now: float | None = None) -> tuple[Event, ...]:
        work = self.work
        stamp = work.now() if now is None else now
        lock = self.root / "round.lock"
        try:
            lease = process_lock.ProcessLock.acquire_exclusive(lock, timeout=0.0)
        except process_lock.LockHeldError as exc:
            msg = "another round is running"
            raise RoundBusyError(msg) from exc
        with lease:
            self._fetch_submissions()
            produced: list[Event] = []
            for feature in work.journal.features():
                state = fold(work.journal.read(feature))
                if state.closed or state.paused or not state.opened:
                    continue
                queue = state.queue()
                if queue:
                    if not self._waiting_on_red_tip(work.tip(feature), state):
                        produced += merge_round(work, feature, state, stamp)
                    continue
                produced += self._maybe_full(feature, state, stamp)
            return tuple(produced)

    def _waiting_on_red_tip(self, tip: str, state: FeatureState) -> bool:
        return state.red_tip == tip and {sub.seq for sub in state.queue()} <= state.red_seen

    def _maybe_full(self, feature: str, state: FeatureState, now: float) -> list[Event]:
        work = self.work
        tip = work.tip(feature)
        if state.policy.one_tier or tip == state.last_tried_tip or not state.since_green:
            return []
        if now - state.last_full_at < state.policy.full_interval_s:
            return []
        return full_check(work, feature, state, now)

    def force_full(self, feature: str, now: float | None = None) -> tuple[Event, ...]:
        work = self.work
        state = self._state(feature)
        stamp = work.now() if now is None else now
        if state.queue() or work.tip(feature) == state.last_tried_tip:
            return ()
        with process_lock.ProcessLock.acquire(self.root / "round.lock", timeout=0.0):
            return tuple(full_check(work, feature, state, stamp))

    def events(self, feature: str, after: int = 0) -> tuple[Event, ...]:
        self._state(feature)
        return self.work.journal.read(feature, after)

    def status(self, feature: str, open_tasks: Sequence[str] = ()) -> Status:
        work = self.work
        state = self._state(feature)
        self._fetch_base(feature, state.base_from, state.base_branch)
        tip = work.tip(feature)
        tree = work.tree(tip)
        green = state.last_green
        behind = self._behind(state, tip)
        queue = tuple(sub.task for sub in state.queue())
        complete = (
            not open_tasks and not queue and not state.suspects and not state.closed and isinstance(green, FullGreen) and green.tree == tree
        )
        return Status(
            feature,
            tip,
            tree,
            queue,
            green,
            tuple(sorted(state.suspects)),
            tuple(sorted(task for task in state.merged if task != SYNC)),
            state.paused,
            state.closed,
            behind,
            complete,
        )

    def candidate(self, feature: str, task: str) -> Path | None:
        self._state(feature)
        ref = self.work.candidate_ref(feature, task)
        found = self.work.repo.refs([ref])
        return self.work.clone if found else None

    def candidate_ref(self, feature: str, task: str) -> str:
        return self.work.candidate_ref(feature, task)

    @property
    def git(self) -> RealRepo:
        return self.work.repo

    @property
    def clone(self) -> Path:
        return self.work.clone

    def branch(self, feature: str) -> str:
        return self.work.branch(feature)

    def sync(self, feature: str) -> Receipt:
        work = self.work
        state = self._state(feature)
        head = self._fetch_base(feature, state.base_from, state.base_branch)
        now = work.now()
        event = work.emit(feature, "submitted", now, task=SYNC, head=head, started_from=head, ref=_base_ref(feature), sync=True)
        return Receipt(feature, SYNC, event.seq)

    def revert(self, feature: str, task: str, dependents: Sequence[str] = ()) -> tuple[Event, ...]:
        state = self._state(feature)
        standing = tuple(name for name in dependents if name in state.merged)
        if standing:
            return (self.work.emit(feature, "revert_refused", self.work.clock(), task=task, dependents=list(standing)),)
        return self._revert(feature, state, (task,))

    def revert_with_dependents(self, feature: str, task: str, dependents: Sequence[str]) -> tuple[Event, ...]:
        state = self._state(feature)
        standing = tuple(name for name in dependents if name in state.merged)
        return self._revert(feature, state, (*reversed(standing), task))

    def _revert(self, feature: str, state: FeatureState, order: tuple[str, ...]) -> tuple[Event, ...]:
        with process_lock.ProcessLock.acquire(self.root / "round.lock", timeout=60.0):
            return revert_task(self.work, feature, state, order)

    def _state(self, feature: str) -> FeatureState:
        state = fold(self.work.journal.read(feature))
        if not state.opened:
            msg = f"unknown feature {feature}"
            raise UnknownFeatureError(msg)
        return state

    def _fetch_submissions(self) -> None:
        self._fetch(str(self.source), _SUBMIT, "the source repository")

    def _fetch_base(self, feature: str, base_from: str, base_branch: str) -> str:
        self._fetch(base_from, f"+refs/heads/{base_branch}:{_base_ref(feature)}", "the base repository")
        return str(self.work.repo.commit(_base_ref(feature)))

    def _fetch(self, where: str, refspec: str, what: str) -> None:
        try:
            self.work.repo.fetch(where, refspecs=[refspec])
        except GitError as exc:
            repair = f"git -C {where} fsck"
            msg = f"cannot read {what} at {where}: {str(exc)[:300]}. Nothing is merged until it is repaired; run `{repair}`"
            raise SourceUnreadableError(msg) from exc

    def _behind(self, state: FeatureState, tip: str) -> int:
        work = self.work
        found = work.repo.refs([_base_ref(state.feature)])
        if not found:
            return 0
        return work.repo.count([str(found[0].sha)], [tip])
