# any-ticket-loop

**Run any ready subtask in a free slot, up to the number of slots.** A tick claims ready tasks from a tracker, hands each to a runner,
watches the runs, and writes every outcome back: closed, parked, waiting for quota, or lost. A new loop over the same tracker, runner and
store carries on after a kill.

**Default view:** `Loop(tracker, dispatch, runner, store, Config(label, holder, slots)).tick()` once per interval; read `Report`, `status()`.

**Opt-ins:** `Config(landing=...)` (a finished run closes only if the landing hook says yes), `max_attempts`, `max_wakes`, `stop_after_parked`,
`priority`, `emit`; `JsonStore(path)` (atomic, one file) or `MemoryStore`; `any_ticket_loop.testing` (`FakeRunner`, `FakeLanding`).

```python
from any_ticket_loop import Config, JsonStore, Loop

loop = Loop(tracker, tracker, my_runner, JsonStore(state_dir / "loop.json"), Config("task", holder="loop-1", slots=3))
while True:
    report = loop.tick()  # report.started, .closed, .parked, .waiting, .lost, .errors
    sleep(30)
```

`tracker` is any `any_tracker` tracker that also dispatches (`BeadsTracker`); `runner` owns processes and answers `poll(run_id)` with
`Running | Done | Failed | Quota | Gone`. The library knows no agent, slot, git or feature.
