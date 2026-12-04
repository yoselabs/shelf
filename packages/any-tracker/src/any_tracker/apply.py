"""Run a plan through a tracker. Every write carries the state it was planned from; the first refusal stops the run."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from any_tracker.plan import Close, Create, Reopen, Rewrite, Step, key_of, line
from any_tracker.tracker import KeyHeldError, TrackerError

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
    """A write was refused. ``done`` is what landed; ``refusals`` is every step the tracker refused, with its error. A stale write
    stops the run (plan again from a fresh read); a key already held is refused and the run goes on, so one clash does not hold back
    the other keys. ``step`` and ``cause`` are the first refusal."""

    def __init__(self, done: tuple[Done, ...], refusals: tuple[tuple[Step, TrackerError], ...]) -> None:
        step, cause = refusals[0]
        self.kind = cause.kind
        text = "; ".join(f"{line(s)}: {e.text}" for s, e in refusals)
        super().__init__(text, tuple(i for _, e in refusals for i in e.ids))
        self.done, self.refusals, self.step, self.cause = done, refusals, step, cause


def apply(tracker: Tracker, plan: Plan) -> tuple[Done, ...]:
    """Perform every write of the plan in order (warnings write nothing) and say what was done."""
    done: list[Done] = []
    refused: list[tuple[Step, TrackerError]] = []
    for step in plan.writes:
        try:
            done.append(Done(step, _run(tracker, step)))
        except KeyHeldError as error:
            refused.append((step, error))
        except TrackerError as error:
            refused.append((step, error))
            raise ApplyError(tuple(done), tuple(refused)) from error
    if refused:
        raise ApplyError(tuple(done), tuple(refused))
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
        closed = tracker.close(now, step.reason)
        if step.comment:  # after the close: a refused close must not leave an open task saying it was closed
            tracker.comment(closed, step.comment)
        return step.held.id
    raise AssertionError(key_of(step))  # a Warn is never written
