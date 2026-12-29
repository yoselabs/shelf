# process-lock

**Stop caring how one process claims a path.** An exclusive `flock` held for as long as the
process wants it; a second process is refused at once, and the kernel lets go when the holder
dies.

```python
import process_lock as pl

lock = pl.ProcessLock.acquire(Path("~/.app/owner.lock").expanduser())
try:
    ...
finally:
    lock.release()          # idempotent; the lock goes with the process's last handle

with pl.ProcessLock.acquire(path):   # or as a context manager
    ...

pl.held()                   # the lock files this process holds now

# wait up to 30 s, telling the user who we wait for; label the record
pl.ProcessLock.acquire(
    path, timeout=30, label="sync", meta={"job": 7},
    on_wait=lambda w: print(f"waiting {w.elapsed:.0f}s for {w.holder}"),
)

pl.holder(path)             # Holder(pid, created, label, meta, start) -- no lock taken
pl.probe(path)              # Probe(held=True, holder=Holder(...)) -- is it held now, by whom; takes and creates nothing
```

## Rules

- **Exclusive.** By default (`timeout=0`) a second process gets `LockHeldError` at once,
  carrying `path`, `holder` and the holder's `pid` when readable (`None` otherwise).
  `timeout=N` waits up to N seconds (`None`: forever), polling and calling
  `on_wait(Waiting(path, elapsed, holder))` each time, then raises.
- **Holder record.** The lock file holds JSON: `pid`, `created`, free-form `label` and `meta`, and `start` (the holder's process start token,
  so a reused pid is not mistaken for the holder; absent in records older versions wrote).
  `holder(path)` reads it without the lock; no host name. Informational only.
- **Probe.** `probe(path)` answers "held now?" without taking the lock (a shared non-blocking `flock` on its own descriptor,
  dropped at once): a missing file is `Probe(held=False)`, a held one carries the record its holder wrote, any other OS error is raised
  (unknown is not free). `holder(path)` alone says who wrote last, not that they still hold.
- **Never broken by default.** A lock the kernel says is held is never taken over. If a wait times out
  and the recorded pid is gone, a forked child kept the descriptor (Python's own descriptors
  are non-inheritable, so only a raw `fork` does); the error reads "held by an inherited
  descriptor; recorded holder pid N is gone" and the caller decides what to do.
- **Stale-holder break (opt-in).** `acquire(..., break_stale=True)` (also on `acquire_exclusive`): when the flock is
  held but the recorded holder (pid and start token) is dead, the lock file is replaced by a fresh one and locked; the
  orphaned descriptor keeps the old file. A live holder is never broken; an absent or unreadable record is not proof of death.
- **Non-reentrant acquire.** `ProcessLock.acquire_exclusive(path)`: a second acquire of the path in this process
  waits or raises like any other holder. Re-entry needs both acquirers reentrant.
- **Released by the kernel.** A `flock` dies with its holder, `kill -9` included: no stale
  lock to clean. The record is a hint for messages.
- **Re-entrant within a process.** Acquiring twice is two handles on one descriptor; the lock
  goes at the last `release`. Not `lockf`: a POSIX record lock is dropped when *any*
  descriptor on the file closes, so an unrelated `open().close()` would end it.
- **Not inherited.** The descriptor is close-on-exec, so a child process does not keep the
  lock after its parent lets go.
- **Failed acquisition.** Until the registry owns the descriptor, refusal and any failure close it, including holder observation, metadata serialization/write/truncate and registry adoption. The original error propagates; no inaccessible kernel lock remains.
- The lock file is created `0600`, with its parent folders by default. Both `acquire` and `acquire_exclusive`
  accept `create_parent=False`: a missing parent raises `FileNotFoundError` naming the lock path immediately,
  without creating folders; an existing parent allows normal locking.

POSIX only (`fcntl`). Stdlib only.
