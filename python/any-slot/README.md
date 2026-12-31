# any-slot

**A pool of reusable git checkouts for agent runs, with a lifecycle the pool enforces.** A run asks for a slot, works in it, and gives it back. The pool guarantees the slot it hands out is clean and passed the repository's own cheap readiness check, and that a slot is never given back with files nobody decided about.

States, all derived from the lease, git and the disk each time: `unprepared` · `ready` · `acquired` (leased to one run) · `dirty` (files nobody handled; cannot be acquired) · `broken` (set aside, never reused).

**Default view:** `pool.acquire(run, commit)` hands out a clean, checked slot or raises one typed error saying why not.

**Opt-ins:** none; saving work (`Save.PAUSE`, `Save.KEEP`), `pinned` and every limit are explicit, so the pool never keeps or retires anything on its own.

```python
pool = Pool(repo, CommandPreparer(prepare_argv=("just", "bootstrap"), ready_argv=("just", "ready"), inputs=("uv.lock",)), os.environ)
with pool.acquire("run-7", "origin/main", ticket="T-12") as slot:
    ...
    slot.finish(Save.PAUSE)
```

Leaving the block without `finish` behaves like `finish()`: leftover files raise `DirtySlotError`, and the slot stays dirty with the files in place. An exception out of the block does the same without raising a second error.

## Rules

- **The pool saves nothing by itself.** `finish()` with files raises. `finish(Save.PAUSE)` keeps one snapshot per run until `settled(run)`; `finish(Save.KEEP)` also writes branch `yose/parked/<run>` and keeps the snapshot until a person drops it. `max_kept` tickets with unreviewed kept work stop `acquire` with `KeptLimitError`.
- **Resume.** `resume(run, at)` restores the run's snapshot into any free slot, exactly (staged, unstaged, untracked, branch), on the commit it started from. A killed holder's slot is found by its recorded owner.
- **Prepared means checked.** `ready` runs on every acquire; `prepare` runs again only when the `inputs` files changed. Both run in their own process group under a timeout and the group is killed afterwards.
- **Whose fault.** Readiness must fail twice, then the same commit is tried in a throwaway checkout. Fails there too: `RepoNotReadyError`, nothing marked broken. Passes there: the slot is set aside under `.broken` and one replacement is tried. A preparer may blame `slot`, `repo` or `environment` itself. `pinned=True` never retires by itself. Two retirements in an hour raise `PoolUnstableError`.
- **Broken slots** are kept up to `max_broken`; one with unsaved work is never deleted (`BrokenLimitError`). `min_free_gb` guards creation (`DiskLowError`).
- **Stray processes** noted through `slot.note_writer(pgid)`, or found by working directory, are stopped before a slot is reused.

CLI: `python -m any_slot [--repo --prepare --ready --input --max-slots --min-free-gb] list|create N|check NAME [--scrub]|shell NAME|save NAME|discard NAME --yes FILE|saved|drop-saved REF|retire NAME|probe|doctor`.

`any_slot.fakes.Script` is a scripted preparer for consumers' tests.

Not here: Unity Library seeding, remote slots.
