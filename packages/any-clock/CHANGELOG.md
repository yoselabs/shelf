# Changelog

## 0.5.0

Additions only; nothing removed or changed.

- `ticks(interval, *, clock, wait, stopped, deadline=None, first_delay=None)`: async iterator of periodic ticks; delay measured after the work (no catch-up burst), stop checked before each wait and before each yield, ends at the deadline.
- `pause(delay, *, clock, wait, stopped, wake=None, every=None) -> Paused`: one wait that ends early on a stop or when `wake()` turns true. `event_wait(event)`: a `wait` that wakes on an `asyncio.Event`.
- `Deadline(at, clock)` (`after`, `remaining`, `expired`) and `poll(read, step, *, settled, wait, delay, deadline, limit, stopped) -> Polled`: re-read until settled, never past a deadline or limit. No retry-on-exception (use a retry library for that).
- `Stopwatch(clock, write, invalidate)` and `Sample`: validated monotonic samples of one run (from task-loop `duration_evidence`; storage and identity stay with the host).
- `JumpWatch(wall, monotonic, on_jump, *, tolerance=1.0)`, `Jump`, `Direction`: wall-clock discontinuity evidence (from task-loop `clock_jumps`). Kept in this package, not its own: same domain, same injected-clock shape, 50 lines, stdlib only.
- `Ids` protocol, `NativeIds`, `SequenceIds` (fake). `any_clock.testing.FakeClock`: a clock whose `wait` advances time.

## 0.4.0

- `utc_stamp(now) -> str` and `parse_stamp(text) -> datetime`: the stored UTC stamp, `2026-11-20T07:05:09Z` (whole seconds, always UTC). Byte-identical to the format any-stt wrote itself. A naive datetime or a text of any other shape raises `ValueError`.

## 0.3.0

- Thread-safe: one lock around all state. The "another thread raises `RuntimeError`" rule is gone. The phase stack is
  shared by every thread (concurrent `phase()` nests in arrival order; `book()`'s donor is the innermost open phase at
  call time); totals still add up to `wall()` under concurrent calls.
- `PhaseClock(..., elapsed=0.0)`: start part-way through, the elapsed seconds owned by `root`; `started` property: the
  back-dated start reading. For a host restoring a run after a re-exec (task-loop `Budget` reload).

## 0.2.0

- `book(phase, seconds) -> float`: move already-measured seconds from the innermost open phase into `phase`, capped at
  what the donor owns; the totals still add up to `wall()`. For hosts that time a wait after the fact (task-loop `Budget.wait`).

## 0.1.0

- `PhaseClock`: nested phases, per-phase totals, limits, exempt phases and a budget.
