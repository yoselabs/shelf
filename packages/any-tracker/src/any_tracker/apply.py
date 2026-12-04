"""Run a plan through a tracker. Every write carries the state it was planned from; the first refusal stops the run."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from any_tracker.plan import Close, Create, Reopen, Rewrite, Step, key_of, line
from any_tracker.tracker import TrackerError

if TYPE_CHECKING:
    from any_tracker.plan import Plan
    from any_tracker.tracker import Tracker


@dataclass(frozen=True)
class Done:
    step: Step
    task_id: str

    @property
    def line(self) -> str:
        return line(self.step, self.task_id)


class ApplyError(TrackerError):
    """A write was refused. ``done`` is what landed before it; the rest of the plan was not tried. Plan again from a fresh read."""

    def __init__(self, done: tuple[Done, ...], step: Step, cause: TrackerError) -> None:
        self.kind = cause.kind
        super().__init__(f"{line(step)}: {cause.text}", cause.ids)
        self.done, self.step, self.cause = done, step, cause


def apply(tracker: Tracker, plan: Plan) -> tuple[Done, ...]:
    """Perform every write of the plan in order (warnings write nothing) and say what was done."""
    done: list[Done] = []
    for step in plan.writes:
        try:
            done.append(Done(step, _run(tracker, step)))
        except TrackerError as error:
            raise ApplyError(tuple(done), step, error) from error
    return tuple(done)


def _run(tracker: Tracker, step: Step) -> str:
    if isinstance(step, Create):
        return tracker.create(step.item)
    if isinstance(step, Rewrite):
        tracker.update(step.held, step.item)
        return step.held.id
    if isinstance(step, Reopen):
        now = tracker.reopen(step.held)
        if now.fingerprint != step.item.fingerprint:
            tracker.update(now, step.item)
        return step.held.id
    if isinstance(step, Close):
        now = step.held
        if step.refresh is not None:
            now = tracker.update(now, step.refresh)
        if step.comment:
            tracker.comment(now, step.comment)
        tracker.close(now, step.reason)
        return step.held.id
    raise AssertionError(key_of(step))  # a Warn is never written
