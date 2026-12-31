# Subtasks in any-tracker, and any-ticket-loop

Two pieces for one use: a feature is a parent task, its subtasks are children with real dependencies, and a loop runs any ready
subtask in a free slot, up to the number of slots, until the feature has no open child. Contract owner for the callers:
the factory's `contracts.md` section 3 (Item parent and needs, Held graph fields, `children`, `ready` unblocked only).

## any-tracker: use, guarantees, API, what it hides

**Use.** A planning step writes a feature with its subtasks; workers claim what is ready; the controller asks "is the feature finished,
or stuck, and on what".

**Guarantees.**
1. `ready` is exactly: open, unclaimed, not parked, every need closed. The fake and bd agree because one contract runs on both.
2. Closed means done. A failed task is never closed, it is *parked*: open, unready, reason kept. Only what needs it waits (`stuck`).
3. A need can only name a sibling; a cycle is refused (`cycle`) with nothing written; `children` of a parent nobody holds fails
   loudly rather than reading as a finished feature.
4. A parent's label is not inherited by children (a sync of the parent's label never closes the leaves).
5. `board` is pure: same children, same answer, whichever tracker read them. A lapsed lease counts as claimable.

**API.** `Item(parent, needs)`, `Held(status, parent, needs, blocked_by, holder, lapsed, parked)`, `Graph.children/add_need/drop_need/unpark`,
`Dispatch.park`, `board`, `order`. **Hides:** bd's parent-child and blocks edges, its transitive blocking, metadata for the parked
reason, the id to key mapping, bd's own `ready`.

### Self-grill

Round 1, edges inside `plan`? Item carries parent and needs so a decomposition is one `plan`/`apply`, but edges are not in the fingerprint:
a settled task is not rewritten when edges differ, and edges change only through `add_need`/`drop_need`. Creates are ordered parents and
needs first, so a crash mid-apply leaves a prefix that the next plan completes (create by key is idempotent).
Round 2, trust bd's `ready`? No: bd treats a blocked parent as blocking its children and has its own `blocked` status; the factory
needs one definition, so readiness is computed from reads (`board`) and bd's `ready` is only a first filter. Parked state: a bd status
would be reshaped by bd itself, metadata is ours.
Round 3, who closes? Park, not close, on failure; the loop never closes without the landing hook saying yes. `park` writes the mark
fenced on the holder first and releases second, so a kill between leaves a parked-and-claimed task whose lapse is harmless (parked
wins over lapsed). Open: `list(label)` fills graph fields only as far as bd's list rows carry them; `children` and `ready` read whole.

## any-ticket-loop: use, guarantees, API, what it hides

**Use.** `Loop(tracker, runner, store, slots, label).tick()` once per interval. It claims ready tasks, hands each to a run, watches
the runs, and puts every outcome back into the tracker.

**Guarantees.**
1. Never more than `slots` runs started and not finished, an uncertain claim counts.
2. A kill at any point loses nothing: the intent is written before each external act; a new `Loop` over the same store, tracker
   and runner adopts live runs, finishes handled results, relaunches vanished runs under the same run id. Every act is replay-safe.
3. A quota wait holds its slot and its claim, takes no new work while any run waits, and is relaunched (same run id, resume) at its time.
4. A failure parks only that task (after `max_attempts`); dependents wait, siblings go on. `stop_after_parked` consecutive parks
   stop taking tickets and say so.
5. A finished run is closed only if the landing hook says yes; otherwise parked with its reason. No hook = close.
6. A lost claim (someone else holds it) stops the run and forgets it.
7. A tracker outage changes nothing and is retried next tick; the clock and ids come in as arguments.

**API.** `Loop.tick() -> Report`, `Loop.status() -> Status`, `Loop.drain()`, `Loop.stop_all()`; `TicketRunner` (`launch`, `poll`, `stop`),
`Landing` (`land`), `Store` (`JsonStore`, `MemoryStore`), outcomes `Done | Failed | Quota | Gone | Running`.
**Hides:** claim and renew rhythm, run id derivation, replay of intents, capacity arithmetic, quota ordering. Does not know slots,
agents, git, models or what a feature is: the runner owns processes (kernel lease, orphan kill stay in the factory runner).

### Self-grill

Round 1, one big supervisor like yosefactory's 1300 lines? No: process supervision (leases, session groups, pid tokens) is the runner's,
behind `poll`; the loop is bookkeeping and policy, so it is testable with a fake runner that survives a loop "kill".
Round 2, who picks order? The tracker's ready order (its priority), re-ranked by an optional stable `priority` key, so a replay picks the same.
Round 3, closing in the loop vs the controller: the contracts say only the controller closes after `merged`; `Landing.land` is
that seam and a slow landing is a known limit (the tick waits). A task with a row in `landing` is retried, never closed twice
(a stale close with the task already closed counts as done).
