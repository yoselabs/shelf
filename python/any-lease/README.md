# any-lease

**Stop hand-rolling "at most N at a time, across processes".** A named resource has `limit` units; a
caller holds one while it works and queues when all are taken. Each unit is a
[process-lock](../process-lock/README.md) flock, so the kernel frees it when its holder dies
(`kill -9` included): no stale lease, no pid to trust. A hold ends only on release or holder death: no expiry, no TTL.
POSIX only (macOS, Linux). Requires `process-lock` (the flock core is reused, not copied), which is itself stdlib-only;
there is no other dependency, and a vendoring consumer copies both packages.

```python
from pathlib import Path
from threading import Event
from any_lease import Leases

leases = Leases(Path("~/.app/leases").expanduser())      # one folder is one table

with leases.acquire("unity", 1, timeout=600, label="bead-7:build") as held:
    print(held.slot, held.waited)                         # which unit, seconds queued

cancel = Event()                                          # set from another thread to stop queuing
leases.acquire("dotnet", 2, cancel=cancel, on_wait=lambda w: print(w.elapsed, w.occupants))

with leases.acquire_all({"unity": 1, "dotnet": 2}) as got:   # name order, whatever the listing
    print([h.name for h in got.held], got.waited)

leases.holders("unity")          # (Occupant(slot, Holder),) -- the units taken now
leases.declare("unity", 1)       # the limit is kept in <root>/unity.limit; later calls may omit it
```

```bash
# hold a unit for a command (signals forwarded, exit code returned); nested runs of the same name just run
python -m any_lease run --root ~/.cache/app/leases unity 1 "bead-7:build" -- ./build.sh   # or ANY_LEASE_ROOT
```

## Claim a key, pace a key

```python
# One unit per free-form key: no .limit file, never waits, None when another process holds it.
held = leases.try_claim(f"model/{cid}", label="model")      # "/" is fine
leases.probe_claim(f"model/{cid}")                          # Probe(held, holder): is it claimed now, by whom; takes nothing
held = await leases.aacquire("gpu", 2, timeout=60)          # the async queue; cancelling the task ends the wait
if held is not None:
    with held:                                              # released on exit and when the process dies
        run_channel(cid)

from any_lease import Pacer
pacer = Pacer(Path("~/.app/pace").expanduser())             # clock=, sleep=, asleep= injectable
pacer.wait("proxy-2081", every=1.0)                         # all processes together: one pass per second
await pacer.apace("proxy-2081", every=1.0)                  # same, sleeping on the event loop
```

- **`try_claim` files.** The key becomes `<root>/claims/<slug>-<16 hex of sha256(key)>.lock`: flat, readable, and two keys
  never share a name. 1,400 keys are 1,400 lock files and no `.limit` file. The lock file is kept after release: removing it
  would let a waiter that opened the old file lock an orphan while a newcomer locks a fresh one, two holders of one key.
  A second claim of one key inside the same process also returns None. `Held` is not None-safe in `with`: test for None first.
- **`Pacer`.** `<root>/<slug>-<hash>.pace` holds the next allowed wall-clock time. A caller reserves `max(now, next)` under
  a flock, stores `slot + every`, drops the lock, then sleeps until its slot: N waiters queue at `every` spacing instead of
  waking together. `wait`/`apace` return the slot; `reserve(key, every)` books and returns it without sleeping, so a queue can
  store it as `next_try_at` (the slot is spent: act at or after it). No retry or backoff inside. The first pass on a key is free. Wall time (`time.time`) so processes agree;
  a clock jump forward delays callers by that jump.

## Block a key: the pool is down

```python
pacer.penalize("proxy-pool", 3600, reason="blocked: cookies")   # one worker saw the block: record it once, returns blocked_until
pacer.wait("proxy-pool", every=1.0)                            # every other worker sleeps through it, then paces as usual
pacer.status("proxy-pool")                                     # PaceStatus(next_slot, blocked_until, reason): a board reads it, no slot booked
```

A worker that sees a pool-wide block penalizes the key once; every other worker sleeps through it; a board reads `status`.
The primitive stores only `max(existing, now + seconds)`; how long, and whether to escalate on a repeat, is the caller's policy.

| Call | Contract |
|---|---|
| `penalize(key, seconds, *, reason="") -> float` | `blocked_until = max(existing, now + seconds)`; returns it; never shortens; `seconds < 0` is `ValueError`; the reason is kept with the block that wins |
| `blocked_until(key) -> float \| None` | wall-clock end of the block, None when not blocked or it has passed; read under the lock |
| `wait` / `apace` / `reserve` | the slot is never before `blocked_until`; unchanged when nothing was penalized |
| `clear(key)` | drops the block (not the booked slots); no-op when none |
| `status(key) -> PaceStatus(next_slot, blocked_until, reason)` | frozen; `next_slot` is what `reserve` would return now; books nothing, creates no file |

The block is `<root>/<slug>-<hash>.block` (JSON), read and written under the key's `.pace` flock, so the slot and the block are one state.

## Rules

- **Counting.** `acquire(name, limit)` tries units `0..limit-1` in order (`<root>/<name>-<slot>.lock`),
  non-blocking, then polls every `poll` seconds (default 0.5).
- **One declared limit.** The first caller that gives a `limit` writes `<root>/<name>.limit` (atomically; racing first
  callers agree on one winner). After that `limit` may be omitted, and a different one raises `ValueError`, in
  `acquire`, `acquire_all` and `holders` alike. An omitted limit on a never-declared name is a `ValueError`. To change a limit, delete the
  file while nothing holds the name.
- **An own limit.** `acquire(name, OwnLimit(n))` and `holders(name, OwnLimit(n))` use units `0..n-1` and never read or write
  `<name>.limit`. Callers on a declared limit share those units, so a newer caller can use more units than older callers
  that still declare fewer, without making them raise (gate-runner's gate slot: older gates declare 1).
- **`python -m any_lease run NAME LIMIT LABEL -- cmd...`** holds a unit for the command's lifetime (`--root` or
  `$ANY_LEASE_ROOT`). SIGINT and SIGTERM go to the command; its exit code is returned (128+n when a signal ended it).
  The command sees `ANY_LEASE_HELD=<names>`: a nested `run` of a name already held by an ancestor runs without taking a
  second unit. It prints once to stderr who it waits for.
- **Ending a wait.** `timeout` (seconds; 0 = try once; None = forever) raises `LeaseTimeoutError(name, limit, occupants)`;
  `cancel` set raises `LeaseCancelledError(name)` and wakes the wait at once. An exception from `on_wait` also ends it.
  Nothing is held after any of them.
- **`acquire_all`** takes one unit of each `(name, limit)` in sorted name order, so two callers listing the same
  names differently cannot wait on each other. `timeout` covers the whole set; a failure part way frees what was
  won. `HeldAll.waited` is the sum.
- **`holders`** reports a unit as taken only while its flock is held, found by a shared flock probe on a separate descriptor, dropped
  at once (a record left behind by a released unit never counts). The probe can make a `timeout=0` acquirer miss that
  unit in the same instant; waiters retry on their next poll. Each `Occupant.holder` is the record the holder wrote
  (`None` for a holder that has not written one yet).
- **Threads.** Units are taken with `process_lock`'s `acquire_exclusive`, which refuses a second acquire of one
  path inside a process, so threads of one process exclude each other without a mutex of this package's own.
- **Holder record.** `label` and `meta` land in the unit's lock file (JSON, readable while the unit is held); a
  waiter sees them in `Waiting.occupants` and `LeaseTimeoutError.occupants`. Host-global: any process, any worktree,
  one `root` folder. macOS and Linux; no Windows (process-lock is `fcntl`).
- **Names** match `[A-Za-z0-9_][A-Za-z0-9_.-]*`; `limit >= 1`; otherwise `ValueError`.
- Release is idempotent; `Held` and `HeldAll` are context managers. The descriptor is not inherited across `exec` (PEP 446), so a spawned command does not keep the unit. A raw `os.fork()`
  without exec does: the child keeps the unit after the holder dies, until the child exits (tested).

## Keep a TTL claim alive (`any_lease.renew`)

For a claim held elsewhere that expires unless renewed (a tracker task claim): you give the renewal (`beat`) and the `ttl`; it
renews every `ttl/3` while the block runs and records `held`/`lost`/`unrenewed`/`fault`. It never acts on a loss; the lapse is judged
conservatively (a held beat counts from its start; two failed beats then a held one read as a lapse).

```python
alive = KeepAlive(renew_claim, ttl=300)            # renew_claim() -> Beat.HELD | Beat.LOST | Beat.UNRENEWED
with keeping(alive):
    ...                                            # the work
alive.word()                                       # Word.HELD, LOST, UNRENEWED or FAULT; what to do is yours
# async: AsyncKeepAlive(async_beat, ttl=300) with `async with akeeping(alive):`
```
