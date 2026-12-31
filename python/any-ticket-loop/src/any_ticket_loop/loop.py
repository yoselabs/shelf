from __future__ import annotations

import time
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING

from any_tracker import Claim, Held, TrackerError

from any_ticket_loop.model import Done, Failed, Gone, Landing, Quota, Report, Row, Running, Status
from any_ticket_loop.store import with_row, without

if TYPE_CHECKING:
    from collections.abc import Callable

    from any_tracker import Dispatch, Tracker

    from any_ticket_loop.model import Outcome, Runner
    from any_ticket_loop.store import Store

type Emit = Callable[[str, str, str], None]


def _quiet(_kind: str, _key: str, _detail: str) -> None:
    return None


@dataclass(frozen=True)
class Config:
    label: str
    holder: str
    slots: int
    landing: Landing | None = None
    max_attempts: int = 2
    max_wakes: int = 6
    stop_after_parked: int = 3
    priority: Callable[[Held], object] | None = None
    now: Callable[[], float] = time.time
    emit: Emit = _quiet

    def __post_init__(self) -> None:
        if self.slots < 1 or self.max_attempts < 1:
            msg = "a loop needs at least one slot and one attempt"
            raise ValueError(msg)


class Loop:
    """One pass per `tick()`; everything it knows is in the tracker, the runner and the store, so a new Loop over the same three carries on."""

    def __init__(self, tracker: Tracker, dispatch: Dispatch, runner: Runner, store: Store, config: Config) -> None:
        self._tracker, self._dispatch, self._runner, self._store = tracker, dispatch, runner, store
        self._label, self._holder, self._slots = config.label, config.holder, config.slots
        self._landing, self._max_attempts, self._max_wakes = config.landing, config.max_attempts, config.max_wakes
        self._stop_after, self._priority, self._now, self._emit = config.stop_after_parked, config.priority, config.now, config.emit
        self._draining = False

    def drain(self) -> None:
        self._draining = True

    def status(self) -> Status:
        state = self._store.read()
        return Status(tuple(state.rows[k] for k in sorted(state.rows)), self._slots, state.streak >= self._stop_after, self._draining, state.streak)

    def stop_all(self) -> Report:
        """Stop every run and give every task back (released, not parked): they are ready again."""
        lost: list[str] = []
        state = self._store.read()
        for key in sorted(state.rows):
            row = state.rows[key]
            self._runner.stop(row.run_id)
            try:
                self._dispatch.release(Claim(row.id, self._holder))
            except TrackerError as error:
                self._emit("release_refused", key, error.text)
            self._store.write(without(self._store.read(), key))
            lost.append(key)
        return Report(lost=tuple(lost))

    def tick(self) -> Report:
        out: dict[str, list[str]] = {k: [] for k in ("started", "closed", "parked", "waiting", "lost", "errors")}
        try:
            held = {h.key: h for h in self._tracker.list(self._label)}
        except TrackerError as error:
            return Report(errors=(f"tracker unreadable: {error.text}",))
        for key in sorted(self._store.read().rows):
            row = self._store.read().rows.get(key)
            if row is None:
                continue
            try:
                self._advance(row, held, out)
            except TrackerError as error:
                out["errors"].append(f"{key}: {error.text}")
        if not self._draining:
            try:
                self._take(held, out)
            except TrackerError as error:
                out["errors"].append(f"taking work: {error.text}")
        return Report(**{k: tuple(v) for k, v in out.items()})

    def _put(self, row: Row) -> Row:
        self._store.write(with_row(self._store.read(), row))
        return row

    def _drop(self, key: str, *, streak: int | None = None) -> None:
        state = without(self._store.read(), key)
        self._store.write(replace(state, streak=state.streak if streak is None else streak))

    def _claim(self, row: Row) -> Claim:
        return Claim(row.id, self._holder)

    def _take(self, held: dict[str, Held], out: dict[str, list[str]]) -> None:
        state = self._store.read()
        if state.streak >= self._stop_after or any(r.state == "waiting" for r in state.rows.values()):
            return
        room = self._slots - len(state.rows)
        if room <= 0:
            return
        free = list(self._dispatch.ready(self._label))
        free += [h for h in held.values() if h.lapsed and not h.parked and not h.blocked_by and h.status == "in_progress"]
        wanted = {h.key: h for h in free if h.key not in state.rows}
        for task in sorted(wanted.values(), key=self._order)[:room]:
            row = self._put(Row(task.key, task.id, "claiming"))
            self._advance(row, {**held, task.key: task}, out)

    def _order(self, task: Held) -> tuple[str, str]:
        return (str(self._priority(task)) if self._priority else "", task.key)

    def _advance(self, row: Row, held: dict[str, Held], out: dict[str, list[str]]) -> None:
        task = held.get(row.key)
        if row.state == "claiming":
            self._claiming(row, task, out)
        elif row.state == "launching":
            self._launch(row, task, out, resume=False)
        elif row.state == "running":
            self._running(row, task, out)
        elif row.state == "waiting":
            self._waiting(row, task, out)
        elif row.state == "landing":
            self._landing_step(row, task, out)
        elif row.state == "closing":
            self._closing(row, out)
        elif row.state == "parking":
            self._parking(row, out)

    def _claiming(self, row: Row, task: Held | None, out: dict[str, list[str]]) -> None:
        if task is None or task.status == "closed" or task.parked:
            self._drop(row.key)
            return
        if not (task.holder == self._holder and task.status == "in_progress"):
            try:
                self._dispatch.claim(task, self._holder)
            except TrackerError as error:
                if error.kind != "stale":
                    raise
                self._drop(row.key)
                return
        self._launch(self._put(replace(row, state="launching")), task, out, resume=False)

    def _launch(self, row: Row, task: Held | None, out: dict[str, list[str]], *, resume: bool) -> None:
        if task is None:
            self._lose(row, "the task is gone from the tracker", out)
            return
        self._runner.launch(task, row.run_id, resume=resume)
        self._put(replace(row, state="running"))
        if not resume:
            out["started"].append(row.key)
            self._emit("started", row.key, row.run_id)

    def _running(self, row: Row, task: Held | None, out: dict[str, list[str]]) -> None:
        outcome = self._runner.poll(row.run_id)
        if isinstance(outcome, Running | Quota):
            if not self._renewed(row, out):
                return
            if isinstance(outcome, Quota):
                self._put(replace(row, state="waiting", wake_at=outcome.until, note=outcome.reason))
                out["waiting"].append(row.key)
                self._emit("quota_wait", row.key, str(outcome.until))
            return
        self._settle(row, task, outcome, out)

    def _settle(self, row: Row, task: Held | None, outcome: Outcome, out: dict[str, list[str]]) -> None:
        if isinstance(outcome, Done):
            self._landing_step(self._put(replace(row, state="landing", note=outcome.summary)), task, out)
            return
        failure = outcome if isinstance(outcome, Failed) else Failed(outcome.reason) if isinstance(outcome, Gone) else None
        if failure is None:
            return
        self._emit("failed", row.key, failure.reason)
        if failure.retry and row.attempt < self._max_attempts:
            self._runner.stop(row.run_id)
            again = self._put(replace(row, state="launching", attempt=row.attempt + 1, wakes=0, note=failure.reason))
            self._launch(again, task, out, resume=False)
        else:
            self._parking(self._put(replace(row, state="parking", note=failure.reason)), out)

    def _renewed(self, row: Row, out: dict[str, list[str]]) -> bool:
        try:
            self._dispatch.renew(self._claim(row))
        except TrackerError as error:
            if error.kind != "stale":
                raise
            self._lose(row, "the claim was lost", out)
            return False
        return True

    def _lose(self, row: Row, why: str, out: dict[str, list[str]]) -> None:
        self._runner.stop(row.run_id)
        self._drop(row.key)
        out["lost"].append(row.key)
        self._emit("lost", row.key, why)

    def _waiting(self, row: Row, task: Held | None, out: dict[str, list[str]]) -> None:
        if not self._renewed(row, out) or self._now() < row.wake_at:
            return
        if row.wakes >= self._max_wakes:
            self._parking(self._put(replace(row, state="parking", note="waited for quota too many times")), out)
            return
        self._launch(self._put(replace(row, wakes=row.wakes + 1)), task, out, resume=True)

    def _landing_step(self, row: Row, task: Held | None, out: dict[str, list[str]]) -> None:
        if self._landing is not None and task is not None:
            landed = self._landing.land(task, Done(row.note), row.run_id)
            if not landed.ok:
                self._parking(self._put(replace(row, state="parking", note=landed.reason or "landing refused")), out)
                return
        self._closing(self._put(replace(row, state="closing")), out)

    def _closing(self, row: Row, out: dict[str, list[str]]) -> None:
        try:
            self._dispatch.close_claimed(self._claim(row), row.note or "done")
        except TrackerError as error:
            if error.kind != "stale":
                raise
            if not self._is_closed(row.key):
                self._lose(row, "the claim was lost before the close", out)
                return
        self._drop(row.key, streak=0)
        out["closed"].append(row.key)
        self._emit("closed", row.key, row.note)

    def _parking(self, row: Row, out: dict[str, list[str]]) -> None:
        self._runner.stop(row.run_id)
        try:
            self._dispatch.park(self._claim(row), row.note)
        except TrackerError as error:
            if error.kind != "stale":
                raise
        streak = self._store.read().streak + 1
        self._drop(row.key, streak=streak)
        out["parked"].append(row.key)
        self._emit("parked", row.key, row.note)

    def _is_closed(self, key: str) -> bool:
        return any(h.key == key and h.status == "closed" for h in self._tracker.list(self._label))

