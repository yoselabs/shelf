# any-clock

Stop attributing time by hand. A nested phase stopwatch: the innermost open phase owns each instant, so time
cannot go unowned, and per-phase totals always add up to wall time. Stdlib only.
Also here: stop-aware waiting (`ticks`, `pause`), `Deadline` and `poll`, `Stopwatch`, `JumpWatch`, `Ids`; see below.

```python
from any_clock import PhaseClock

clock = PhaseClock(time.monotonic, {"review": 600}, exempt={"lane", "network"}, budget=10800)
with clock.phase("review"):
    with clock.phase("push"):  # review pauses while this runs
        ...
clock.totals()   # {"run": ..., "review": ..., "push": ...}
clock.charged()  # seconds outside the exempt phases: the budget spent
clock.over()     # [("review", spent, 600)] once past its limit; ("charged", spent, 10800) past the budget
```

| call | job |
|---|---|
| `PhaseClock(now, limits=, root=, exempt=, budget=, elapsed=)` | start the stopwatch; `budget` caps `charged()`; unphased time goes to `root`; `elapsed` starts it part-way (seconds already run, all in `root`) |
| `started` | the `now()` reading the clock counts from: construction reading minus `elapsed` |
| `phase(name)` | context manager; nests, the inner phase pauses the outer, exceptions close it |
| `book(phase, seconds)` | move seconds you measured yourself out of the innermost open phase into `phase`; capped at what that phase owns, returns what moved |
| `current()` / `wall()` | the owning phase / seconds since start |
| `total(name)` / `totals()` | live seconds per phase |
| `charged()` | seconds in non-exempt phases |
| `over()` | `(phase, spent, limit)` for limited phases past their limit, plus `("charged", spent, budget)` |

```python
clock.book("network", waited)  # waited seconds measured elsewhere; the open phase gives them up, wall() is unchanged
```

Restore after a restart: the host stored how long the run had gone and how much of it was waiting.

```python
clock = PhaseClock(time.time, exempt={"wait"}, budget=10800, elapsed=elapsed)  # started == time.time() - elapsed
clock.book("wait", waited)  # capped at elapsed, moved out of root
```

Thread-safe: one lock guards all state, so `book()` from many threads (check lanes) is safe and `sum(totals().values()) == wall()` (within float rounding) holds throughout. The phase stack is shared by every thread, not per thread: `phase()` from two threads at once nests in arrival order, an exit pops the innermost open phase, and `book()`'s donor is the innermost open phase at call time. Contract: [CONTRACT.md](CONTRACT.md).


## Waiting, polling, evidence (0.5)

Every helper takes its time as arguments (`clock`: a monotonic reading, `wait`: an async wait, `stopped`: a predicate) and owns no thread, signal, process or state.

```python
stop = asyncio.Event()
async for n in ticks(30, clock=time.monotonic, wait=event_wait(stop), stopped=stop.is_set):
    await renew()                       # the 30 s delay starts after this returns; a stop ends the loop at once

await pause(delay, clock=time.monotonic, wait=event_wait(stop), stopped=stop.is_set, wake=slot_freed, every=0.2)  # Paused.WOKEN | STOPPED | ELAPSED

done = await poll(read, resume, settled=is_done, wait=asyncio.sleep, delay=2, limit=5, deadline=Deadline.after(600, time.monotonic))
done.value, done.settled               # the last value, and whether it settled
```

| call | job |
|---|---|
| `ticks(interval, ...)` | yield 0, 1, 2... each `interval` after the previous body returned; stop checked before the wait and before each yield; `deadline` ends it; `first_delay=0` yields the first tick at once; `interval <= 0` raises at call time |
| `pause(delay, ...)` | one wait; `wake` is polled every `every` seconds |
| `Deadline(at, clock)` | `after(seconds, clock)`, `remaining()`, `expired()`; `at` is a plain float a host can store |
| `poll(read, step, ...)` | read once, then wait and `step` until `settled`; ends on `limit`, deadline or stop; exceptions propagate, nothing is retried |
| `Stopwatch(clock, write, invalidate)` | `sample()`, `mark_command()`, `seal()`: validated, non-regressing `Sample`s of one run; a bad clock invalidates and stops, never raises into the work |
| `JumpWatch(wall, monotonic, on_jump)` | `sample()` returns the `Jump` when wall and monotonic deltas differ by more than `tolerance` |
| `Ids`, `NativeIds`, `SequenceIds` | `hex()`, `uuid()`, `token(nbytes)` as an injected port, with a deterministic fake |
| `any_clock.testing.FakeClock` | `clock`, `wait` (advances time, records `waits`), `advance` |

Not a retry library: poll re-reads a state, it does not retry a raised exception.
