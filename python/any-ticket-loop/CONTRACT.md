# any-ticket-loop

Status: **candidate**. Shape: flexible. Protection is not yet earned by a live consumer.

`Loop.tick()` is one pass: it reads the tracker's tasks, advances every row in the store, then takes new work. Every external act (claim,
launch, close, park) is preceded by a row that says what is about to happen, so a new `Loop` over the same tracker, runner and store replays
it safely: a live run is adopted (the runner's `launch` is idempotent by run id `<key>#<attempt>`), a claim already held is not claimed again,
a close that finds the task already closed counts as done, a park is released-and-marked in one order. A tracker that cannot be read ends the
tick with `Report.errors` and changes nothing.

Capacity: rows (claiming, running, waiting, landing, closing, parking) never exceed `slots`. A row in `waiting` (quota) keeps its slot and
claim (renewed each tick), and while any run waits no new task is taken. At `wake_at` the same run id is launched again with `resume=True`,
at most `max_wakes` times, then the task is parked. `Failed(retry=True)` and `Gone` launch the next attempt (`max_attempts`), then park;
`Failed(retry=False)` parks at once. Parking stops the run first, then `Dispatch.park`; a task parks alone, so only its dependents wait.
`stop_after_parked` parks in a row (reset by any close) stop taking tasks; `status().halted` says so.

A finished run is closed through `Dispatch.close_claimed`, but only when `Config.landing.land(task, done, run_id)` returns `Landed(ok=True)`
(it must be idempotent by task key and run id; an exception from it leaves the row in `landing` and is raised out of `tick`). A lost claim
(`stale` on renew) stops the run and forgets the row. Candidates are `Dispatch.ready` plus tasks of the label whose lease lapsed, in
the tracker's order (its priority), re-ranked by `Config.priority` when given (a stable sort, so ties keep the tracker's order). `drain()` takes nothing new; `stop_all()` stops every run and releases every claim.
