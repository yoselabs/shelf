from __future__ import annotations

from typing import TYPE_CHECKING

from git_porcelain import RefUpdated

from any_land.model import UnknownFeatureError

if TYPE_CHECKING:
    from any_land.journal import FeatureState
    from any_land.model import Event
    from any_land.work import Work

__all__ = ["revert_task"]


def revert_task(work: Work, feature: str, state: FeatureState, order: tuple[str, ...]) -> tuple[Event, ...]:
    now = work.clock()
    events: list[Event] = []
    for name in order:
        merged = state.merged.get(name)
        if merged is None or not merged.sha:
            msg = f"{name} is not merged into {feature}"
            raise UnknownFeatureError(msg)
        done = _one(work, feature, state, name, now)
        events.append(done)
        if done.kind != "reverted":
            break
    return tuple(events)


def _one(work: Work, feature: str, state: FeatureState, task: str, now: float) -> Event:
    sha = state.merged[task].sha
    tip = work.tip(feature)
    wt = work.worktree(feature, tip)
    try:
        done = work.repo.try_run(wt.path, "revert", "-n", "-m", "1", sha)
        if done.rc:
            wt.reset(tip, mode="hard")
            return work.emit(feature, "revert_failed", now, task=task, reason=done.err[-2000:])
        message = f"Revert {task} from {feature}\n\nFeature: {feature}\nTask: {task}\nReverts: {sha}\nIntegrated-by: yose-integrate"
        work.repo.run(wt.path, "commit", "-q", "--no-verify", "--allow-empty", "-m", message)
        new = work.repo.run(wt.path, "rev-parse", "HEAD").out.strip()
        checked = work.check(wt, state.policy, "quick")
        if not checked.ok:
            wt.reset(tip, mode="hard")
            return work.emit(
                feature,
                "revert_failed",
                now,
                task=task,
                reason="the quick check fails after the revert",
                report_ref=work.report(feature, task, checked),
            )
        if not isinstance(work.repo.update_ref(work.branch(feature), new, expected=tip), RefUpdated):
            return work.emit(feature, "revert_failed", now, task=task, reason="the branch moved")
        state.merged.pop(task, None)
        return work.emit(feature, "reverted", now, task=task, revert_sha=new, reverts=sha)
    finally:
        work.discard(feature)
