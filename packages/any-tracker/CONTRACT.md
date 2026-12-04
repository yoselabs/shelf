# any-tracker

Status: **candidate**. Shape: flexible. Protection is not yet earned by a live consumer.

`plan(wanted, held, policy)` is pure: no I/O, no clock, steps in key order, the same input the same plan. `held` is a list of plain
`Held(id, key, fingerprint, closed, touched, version)`, never a client, so a cached read can stand in for a fresh one. Two wanted
items on one key raise `ValueError`; two open tasks on one key are a `Warn`, never a guess.

`Tracker` keys a task by an external ref it holds. `create` refuses with `TrackerError("key_held")` when any task holds the key (a
tracker that cannot keep a key unique, bd among them, checks before and after the write). `update`, `close` and `reopen` take the `Held`
they were planned from and raise `TrackerError("stale")` with nothing written when the task is no longer in that state; each returns the
`Held` it leaves behind. `apply` stops at the first refusal with `ApplyError(done, step, cause)`.

`BeadsTracker`: key = external ref; `version` = bd's (status, assignee), the two states bd's `--if-` fences compare; `close` is a
same-value fence update then a close (two bd calls), the others one call. `touched` = assignee, in progress, or `comment_count > 0`.

`any_tracker.testing.tracker_contract(make)` runs every tracker, the fake and real bd alike: tests/test_apply.py, tests/test_beads.py.
