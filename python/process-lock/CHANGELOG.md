# process-lock — changelog

AI-facing only: one line per contract-shape change, arrow notation. No prose, no rationale
(see the ledger for why). Read this before source/README when reconciling a pin
(agent-loop.md WORKFLOW: RECEIVE).

- 0.9.0: lock record `{pid, created, label, meta, start}` ⇒ `+ ns` (the writer's `/proc/self/ns/pid`); `Holder` ⇒ `+ ns=None`; new `holder_alive(Holder) -> bool` and `pid_namespace() -> str | None` (exported): a holder recorded from another pid namespace is never judged gone by its pid (its pid means nothing here), `LockHeldError` and `break_stale` use it; same-namespace and old records unchanged
- 0.7.0: `acquire`/`acquire_exclusive(..., break_stale=False)` ⇒ `+ create_parent=True`; False + missing parent ⇒ `FileNotFoundError` naming the lock path, no folders created, no wait; default unchanged
- 0.6.0: new `probe(path) -> Probe(held, holder=None)` (frozen, exported): shared non-blocking flock on a separate descriptor, dropped at once; takes and creates nothing; missing file ⇒ `Probe(False)`; other OSError raised (unknown, not free); `holder` is the record read from the held file; no breaking change
- 0.5.0: `acquire`/`acquire_exclusive(path, *, timeout, on_wait, label, meta)`  ⇒  `+ break_stale=False`; True ⇒ a held lock whose recorded holder (pid, start) is dead gets its lock file replaced and is taken; live holder never broken; default unchanged
- 0.4.0: breaking  ⇒  `acquire(path, *, timeout, on_wait, label, meta)` loses `reentrant=` (always re-entrant); new `ProcessLock.acquire_exclusive(path, *, timeout, on_wait, label, meta)` (the old `reentrant=False`: a second acquire in this process waits or raises `LockHeldError`)
- 0.2.0: `acquire(path)` only  ⇒  `acquire(path, *, timeout=0.0, on_wait=None, label=None, meta=None, reentrant=True)`; `timeout` seconds to wait (None: forever), `on_wait(Waiting(path, elapsed, holder))` per poll, expiry ⇒ `LockHeldError`
- 0.2.0: lock-file body bare pid  ⇒  JSON `{pid, created, label, meta}`; new `holder(path) -> Holder | None` reads it without the lock (bare-pid files still parse)
- 0.2.0: `reentrant=False` ⇒ a second acquire of the path in the same process waits or raises `LockHeldError` (pid = own); re-entry needs both acquirers reentrant
- 0.2.0: `LockHeldError(path, pid)`  ⇒  `LockHeldError(path, pid, holder=None)`; new exports `Holder`, `Waiting`, `holder`
- 0.2.0: tests: `test_held_names_what_this_process_holds` asserted the file body is the bare pid  ⇒  asserts `holder(path).pid`
- 0.2.0: a held lock is never broken; timeout while the recorded pid is dead ⇒ `LockHeldError` text "held by an inherited descriptor; recorded holder pid N is gone" (`.path/.pid/.holder` kept); no subprocess, no /proc

- 0.2.1: failed acquire could retain an unregistered descriptor/kernel lock after metadata or holder-read failure ⇒ the acquisition owns and closes its descriptor until registry adoption; no public API change

- 0.3.0: lock-file record `{pid, created, label, meta}`  ⇒  `{pid, created, label, meta, start}`; `start` is the holder's process start token (stream-proc `proc_start`), appended last, omitted where the OS has no process table; records without it (older files, bare pid) still parse
- 0.3.0: `Holder(pid, created, label, meta)`  ⇒  `Holder(pid, created, label, meta, start=None)`
- 0.3.0: the "inherited descriptor; recorded holder pid N is gone" test was `os.kill(pid, 0)` (a reused pid looked alive)  ⇒  `stream_proc.alive(pid, start)`; a record with no `start` keeps the pid-only answer
- 0.3.0: new dependency `stream-proc>=0.10.0,<1` (stdlib-only, imports no sibling: no cycle)
