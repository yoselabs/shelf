# any-tracker

Status: **candidate**. Shape: flexible. Protection is not yet earned by a live consumer.

`plan(wanted, held, policy)` is pure: no I/O, no clock, steps in key order, the same input the same plan. `held` is a list of plain
`Held(id, key, fingerprint, closed, touched, version)` (the fingerprint is of title, body and acceptance), never a client, so a cached read can stand in for a fresh one. Two wanted
items on one key raise `ValueError`; two open tasks on one key are a `Warn`, never a guess.

`Tracker` keys a task by an external ref it holds. `create` refuses with `TrackerError("key_held")` when any task holds the key (a
tracker that cannot keep a key unique, bd among them, checks before and after the write). `update`, `close` and `reopen` take the `Held`
they were planned from and raise `TrackerError("stale")` with nothing written when the task is no longer in that state; each returns the
`Held` it leaves behind. `apply` stops at a stale or failed write with `ApplyError(done, refusals)`; a `key_held` refusal is collected and the run goes on, and the
error comes at the end with every refusal. A close writes the task first and its why-comment after, so a refused close leaves no comment.

`BeadsTracker`: key = external ref; `version` = bd's (status, assignee), the two states bd's `--if-` fences compare; `close` is a
same-value fence update then a forced close (two bd calls; bd refuses a non-assignee otherwise), the others one call. `touched` = assignee,
in progress, or a comment the adapter did not write (its own end in `[any-tracker]`). `Held.close_reason` is bd's; the sync's own reasons
plan a `Reopen` when the work is owed again. Of two creates racing for a key the earlier by (created_at, id) keeps it.

`Dispatch` is a separate, optional protocol (a tracker that cannot lease work, GitHubTracker today, does not implement it). `ready(label)` returns the
tasks free to claim; none is `[]`, an unreadable tracker raises `TrackerError("failed")`. `claim(task, holder)` returns `Claim(id, holder)` or raises
`stale` (taken, closed, or a lapsed lease it could not reclaim). `renew`, `release` and `close_claimed` raise `stale` when the claim was lost
(released, closed, or expired and reclaimed by another holder) and write nothing. `BeadsTracker` holds the lease in bd itself: `claim` takes bd's lease, `renew` is
`heartbeat`, expiry is `lease_expires_at`, `claim` reclaims a lapsed lease (`bd reclaim --id`, a no-op unless it is stale) and retries once, `close_claimed` is
`Bd.close_owned`. The holder is the `Bd`'s actor: one `BeadsTracker` per holder. A lapsed lease nobody reclaimed is still the holder's, so its renew and close succeed.

`any_tracker.testing.tracker_contract(make)` runs every tracker, the fake and real bd alike: tests/test_any_tracker_apply.py, tests/test_any_tracker_beads.py.

Subtasks (`Graph`, with `Dispatch.park`): `Item(parent, needs)` name a parent and the tasks that must close first by key; all must already exist and share the parent. A task's `needs` are all its blockers, `blocked_by` the unclosed ones, closed meaning done (a failed task is parked, never closed, so only what needs it waits). `Dispatch.ready` returns open, unclaimed, unparked, unblocked tasks; `claim` refuses a parked or blocked one with `stale`. `park(claim, reason)` releases the claim and marks the reason (one write fenced on the holder, then the release, so a kill between leaves it parked and unready); `Graph.unpark` is the person's or controller's act and raises `stale` on a task that is not parked. `needs`, `blocked_by`, and `children` come back sorted by key (bd gives no order that means anything); `ready` keeps the tracker's own order, which is its priority order. `children(parent_key)` of a parent no task holds raises `failed`, never an empty list. `add_need` raises `cycle` and writes nothing. `board(children)` is pure: the same answer for every adapter. A lapsed lease (`Held.lapsed`) is claimable, so a killed worker's task comes back. A parent used as a feature carries a label no leaf carries, since `ready(label)` is by label and a parent is open work too. `list(label)` reports graph fields only as far as the tracker's list read carries them; `children` and `ready` read each task whole.
