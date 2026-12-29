# Phase stopwatch

Status: **candidate**. Shape: flexible. Protection is not yet earned by a live consumer.

- `PhaseClock(now, limits=None, *, root="run", exempt=(), budget=None, elapsed=0.0)`: `now` is a monotonic seconds callable; `limits` maps phase to seconds; `budget` caps `charged()`; `elapsed` is seconds the clock has already run, all owned by `root` (negative, NaN or infinite raises `ValueError`). `wall()` includes it. `started` = the construction `now()` reading minus `elapsed`.
- `phase(name)`: context manager; the innermost open phase owns every instant, the outer one pauses. An exception still closes the phase and books its time.
- Time outside any `phase()` belongs to `root`. Invariant: `sum(totals().values()) == wall()` (within float rounding).
- `book(phase, seconds) -> float`: move already-measured seconds from the innermost open phase at call time (the donor, `current()`) into `phase`; returns what moved. Capped at the donor's total (no total goes negative); `seconds` <= 0 or NaN moves 0; booking into the donor itself moves 0. Keeps `sum(totals().values()) == wall()` (within float rounding); a booked exempt phase lowers `charged()`.
- `current()`, `total(name)` (live while open; 0 if never entered), `totals()`, `wall()`.
- `charged()`: seconds in non-exempt phases. `over()`: `[(phase, spent, limit)]` for limited phases strictly past their limit, then `("charged", spent, budget)` when `charged()` is past `budget`.
- A `now` stepping back books nothing, and nothing is booked twice when it recovers (high-water mark).
- Thread-safe: one lock guards all state; no time is lost or double counted under concurrent calls, so `sum(totals().values()) == wall()` (within float rounding) holds. The phase stack is shared by every thread: `phase()` from two threads at once nests in arrival order, a phase exit pops the innermost open phase (whichever thread leaves), and `book()`'s donor is the innermost open phase at call time. `now` is called under the lock and must not call back into the clock.
- Restore: `PhaseClock(now, elapsed=e)` then `book("wait", w)` moves `min(w, e)` out of `root`.
- The clock cannot stop a caller entering the wrong phase.

Waiting (0.5), all taking `clock` (monotonic seconds), `wait` (`async (seconds) -> None`) and `stopped` (`() -> bool`) as arguments; none owns a thread, signal, process or state:

- `ticks(interval, *, clock, wait, stopped, deadline=None, first_delay=None)`: `interval` not positive (or NaN) raises `ValueError` at the call. Yields 0, 1, 2...; each wait starts after the consumer's body returns (no catch-up burst); `stopped()` is checked before each wait and again before each yield; with a `deadline` the wait is clipped to it and the iteration ends when `clock()` reaches it. `first_delay` (not negative) replaces the first wait; 0 yields the first tick at once.
- `pause(delay, *, clock, wait, stopped, wake=None, every=None) -> Paused`: `ELAPSED`, `STOPPED` (checked before every wait and after it) or `WOKEN` (`wake()`, polled after each `every`-second wait, never before the first; `wake` and `every` go together). `delay` not positive raises.
- `event_wait(event)`: a `wait` that returns early when the `asyncio.Event` is set and on timeout.
- `Deadline(at, clock)`: `expired()` is `clock() >= at`; `remaining()` never negative.
- `poll(read, step, *, settled, wait, delay, deadline=None, limit=None, stopped=...) -> Polled(value, settled, steps)`: `read` once; while not settled, check limit, stop and deadline, wait, check stop and deadline again, then `step`. No step starts after the deadline, a stop or the limit. Exceptions propagate.
- `Stopwatch(clock, write, invalidate)` with `sample()`, `mark_command()`, `seal()`: `Sample(number, elapsed, command_offset, sealed)` with `elapsed` non-decreasing and `command_offset <= elapsed`. A non-finite or backward clock calls `invalidate` once and stops it; a failing `write` stops it; neither raises into the caller; a sealed stopwatch writes nothing more.
- `JumpWatch(wall, monotonic, on_jump, *, tolerance=1.0)`: `sample()` returns and reports a `Jump` when `abs(wall delta - monotonic delta) > tolerance`; an error from `on_jump` is swallowed. Evidence only, never scheduling.
- `Ids` (`hex`, `uuid`, `token(nbytes)`), `NativeIds`, `SequenceIds` (deterministic, one counter).

No consumer app is imported. Executable acceptance: `tests/`.
