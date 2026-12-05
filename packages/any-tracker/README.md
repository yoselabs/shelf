# any-tracker

**Stop caring which tracker holds your tasks.** Say which tasks you want, read which the tracker holds, and get a plan of creates,
rewrites, closes, reopens and warnings; apply it through any tracker that keeps an external ref. The plan is a pure function; every
write carries the state it was planned from, so a stale read fails loudly instead of making a duplicate.

**Default view:** `plan(wanted, held)` then `apply(tracker, plan)`; each `Done.line` is one line of the sync's log.

**Opt-ins:** `Policy` (never create, leave tasks no item names, reopen instead of warn); `any_tracker.beads.BeadsTracker` (the `beads` extra brings beads-client); `any_tracker.testing` (`FakeTracker`, `tracker_contract`).

```python
from any_tracker import Item, apply, plan
from any_tracker.beads import BeadsTracker
from beads_client import Bd

tracker = BeadsTracker(Bd("sync", cwd=repo, env=os.environ))
wanted = [Item("kb:a/b", "Build a/b", "what, why, how, when", labels=("kb",), acceptance="a/b builds and its tests pass")]
steps = plan(wanted, tracker.list("kb"))          # no I/O in plan: held is plain data
for done in apply(tracker, steps):                # ApplyError on a stale or failed write, or after every key_held; what landed is in .done
    print(done.line)                              # "create t-1 kb:a/b"
```

## Outcomes of `plan`

| wanted | held | step |
|---|---|---|
| owed | none | `Create` (not under `Policy(create=False)`) |
| owed | open, text differs | `Rewrite` |
| owed | closed only | `Warn("closed_owed")`, or `Reopen` under `Policy(closed_owed="reopen")` with one closed holder |
| done (`owed=False`) | open | `Close`, the text refreshed first when the item has a title and it differs |
| none | open | `Close` (a comment says why when the task was touched); none under `Policy(absent="leave")` |
| any | two open on one key | `Warn("duplicate_key")`, nothing written |
| none | labelled, no key | `Warn("unkeyed")` |

A task is the same when the fingerprint of its title, body and acceptance is (`Item.acceptance`: what must be true for the task to be done, written by the caller; required on any item with a title). `Held.touched`: claimed, in progress, or holding a comment.
