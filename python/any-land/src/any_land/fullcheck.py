from __future__ import annotations

from typing import TYPE_CHECKING

from any_land.bisect import first_failing
from any_land.model import CheckResult

if TYPE_CHECKING:
    from git_porcelain import RealWorktree

    from any_land.journal import FeatureState
    from any_land.model import Event
    from any_land.work import Work

__all__ = ["full_check"]


def full_check(work: Work, feature: str, state: FeatureState, now: float) -> list[Event]:
    tip = work.tip(feature)
    events: list[Event] = []
    wt = work.worktree(feature, tip)
    try:
        result = work.check(wt, state.policy, "full")
        if not result.ok and _flaky(work, wt, state, tip, result):
            events.append(work.emit(feature, "flaky", now, tests=list(result.failed), tier="full"))
            result = _GREEN
        if result.ok:
            events.append(work.emit(feature, "full_green", now, tip=tip, tree=work.tree(tip), via="full"))
            return events
        culprit = _find(work, wt, state, tip)
        report = work.report(feature, "full", result)
        if culprit is None:
            events.append(work.emit(feature, "tip_red", now, tip=tip, report_ref=report))
            return events
        events.extend(
            (
                work.emit(feature, "full_red", now, tip=tip, task=culprit[0], merge_sha=culprit[1], report_ref=report),
                work.emit(feature, "culprit", now, task=culprit[0], merge_sha=culprit[1], tip=tip),
            )
        )
        return events
    finally:
        work.discard(feature)


def _flaky(work: Work, wt: RealWorktree, state: FeatureState, tip: str, result: CheckResult) -> bool:
    if not result.failed:
        return False
    wt.reset(tip, mode="hard")
    return work.check(wt, state.policy, "full", tuple(result.failed)).ok


def _find(work: Work, wt: RealWorktree, state: FeatureState, tip: str) -> tuple[str, str] | None:
    chain = state.since_green
    if not chain:
        return None
    wt.reset(tip, mode="hard")
    first = work.check(wt, state.policy, "full")
    only = first.failed

    def fails(index: int) -> bool:
        wt.reset(chain[index][1], mode="hard")
        return not work.check(wt, state.policy, "full", only).ok

    low = first_failing(len(chain), fails)
    wt.reset(chain[low][1], mode="hard")
    if work.check(wt, state.policy, "full", only).ok:
        return None
    if low == 0 and state.last_green is not None:
        wt.reset(state.last_green.tip, mode="hard")
        if not work.check(wt, state.policy, "full", only).ok:
            return None
    return chain[low]


_GREEN = CheckResult(ok=True)
