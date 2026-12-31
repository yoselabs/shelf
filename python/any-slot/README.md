# any-slot

**A pool of reusable git checkouts for agent runs, with a lifecycle the pool enforces.** Slots are made on demand, a slot is `ready` only
after the repository's own cheap readiness command passed in it, and a slot cannot be handed out or given back dirty.

States: `ready` (clean, prepared, checked) · `acquired` (leased to one run) · `dirty` (uncommitted files nobody handled; cannot be acquired) ·
`broken` (set aside for inspection, never reused).

```python
pool = any_slot.Pool(repo, base="origin/main", max_slots=3, prepare=("just", "bootstrap"), ready=("just", "ready"))
with pool.acquire("run-7") as lease:    # makes a slot when there is room and none is ready
    ...                                  # work in lease.path; leaving with files left parks them on parked/run-7
pool.list()                              # every slot, its state, leftover files
pool.resolve("slot-1", "park")           # clear a dirty slot: park (default) or discard, then re-prove ready
```

CLI: `any-slot [--repo --base --max --prepare --ready --input --max-broken] list|create [N]|check NAME|resolve NAME [--discard]|retire NAME`.

## Rules

- **Prepared means checked.** `ready` is a cheap command the repository picks (not its full gate); it runs on every acquire, and `prepare` runs again only when an `--input` file changed. One retry, then the slot is not ready.
- **Slot or repository?** When readiness fails, the base commit is tried in a throwaway checkout. Fails there too: `RepoNotReadyError`, no slot is marked broken. Passes there: this slot is broken, set aside, replaced.
- **Release refuses a dirty tree** unless told `park` (commit to `parked/<run>`, then back to base and proved ready), `discard`, or `leave` (state `dirty`).
- **A holder that died** leaves the slot `dirty` or `ready` by what the tree holds; the next `list` or `acquire` notices.
- **Broken slots are kept** under `<root>/.broken`, at most `max_broken`. Clean ones are removed oldest first; one with unsaved work is never deleted: creation raises `BrokenLimitError` until someone looks.
- `max_slots` caps live (non-broken) slots; broken ones do not count.

Not here yet: stopping stale writer processes and waiting-snapshot resume (still in yosefactory's `slots.py` and `writers.py`), Unity Library seeding.
