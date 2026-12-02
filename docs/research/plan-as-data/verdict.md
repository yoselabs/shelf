# Plan as data: the cost verdict

Pilot: bead `shelf-yw1a`, package `any-plan` (candidate), pilot target `any-mailbox` `take` and `post`
(`packages/any-plan/tests/pilot_mailbox.py`). Every number below was measured in this change.

## Verdict

Keep as a candidate for **small, lock-and-file shaped functions where a failure path leaks something**. Do not spread it to
general code. It found no bug in any-mailbox (the real code is correct); it found both planted mutants at once.

| question | answer | measured |
|---|---|---|
| Does the checker reject an undeclared effect? | yes: `invalid-yield`; also a wrong response type (`bad-return`) and an un-timed `Run` (`missing-argument`) | `tests/rows.py` (4 pinned ignores, `unused-ignore` is an error) and `test_rows.py` (checker on a copy without the ignores: exactly those 4 errors) |
| Did the model find a real bug in any-mailbox? | no. `take` and `post` hold `balanced_locks` and `locked_effects` on all 8 paths of `take`; the real code uses `with`, which gives the release for free | `test_mailbox_pilot.py` |
| Would it find the bug a rewrite invites? | yes: a program that releases on the happy path only leaks the lock on a failed read or unlink; an unlocked take is caught by `locked_effects` | same file, two mutants |
| Does the simulation find a race the model cannot? | yes: two takers on one message, the locked take gives it to exactly one on 100 of 100 seeds; the unlocked take gives it to both on some seeds; a seed replays | `test_sim.py` |

## Cost

| cost | finding |
|---|---|
| Syntax weight | `Mailbox.take` is 7 body lines with `with`; the program is 11: every call is `yield from do(Effect(...))`, the lock needs an explicit `try/finally`, the return type names the row. About 1.5x lines, and every line reads differently. |
| Stack traces | An exception inside a program shows the `do` frame (`return (yield effect)`) and the interpreter frame (`program.throw(...)`), not the caller of the effect. Two extra frames per nesting level of `yield from`. The OS error is kept as `__cause__` in `run`. Readable, not good. |
| Async | **Programs are synchronous generators.** The simulation interpreter runs them as asyncio tasks on a seeded loop with a virtual clock and was run (`test_sim.py`: concurrent takers, 3 x 3600 virtual seconds in under a second real). There is no real async interpreter, and an `async def` program cannot `yield from`; an async generator cannot return a value. Not supported, not run. |
| Enumeration | Paths multiply per effect: n sequential `Run` effects with 3 outcomes each give 3^n paths (n=8: 6561 paths 0.05 s; n=10: 59049 paths 0.68 s). Replay re-runs the prefix on each path, so cost is paths x depth. `max_paths` (default 20000) and `max_depth` raise `ExplosionError`. `take` has 8 paths, `post` fewer. A loop around an effect has no bound unless the program bounds it. |
| A `finally` that yields | A generator closed mid-way answers `GeneratorExit` with the `Release` yield, which Python reports as `RuntimeError`. The model interpreter suppresses it when it drops an unfinished branch; the real one does the same. A program author must know this. |
| Model fidelity | `explore` assumes outcomes are independent of state: a `Read` after a successful `Write` may still answer `None`. Invariants that need state (the message is taken once) belong to the simulation, whose `World` holds files and locks. |

## Effect-TS comparison (peer questions, answered by running)

| question | answer | where |
|---|---|---|
| Can a generator body branch on a response? | yes (`if rc != 0`, loops, `try/finally`); the body is opaque to static inspection, so analysis means running it, which `explore` does | `test_model.py` |
| `Effect<A, E, R>` in one alias on pyrefly 1.3.2? | yes: `type Eff[A, E, R] = Generator[R, Any, A \| E]` (R = the yield row, E = a flat union returned and narrowed by `match` + `assert_never`). Rejected: a missing requirement (`invalid-yield`), an undeclared error (`bad-return`), an unhandled error member (`bad-argument-type` on `assert_never`); the fully handled caller is clean. The error channel is a return value, so nothing forces a caller to look at it: `unused-call-result` is off in this repo | `tests/rows.py` (7 pinned) |
| Reusable "every Acquire has its Release on every path"? | `balanced_locks`, checked per enumerated path; a failed Acquire holds nothing | `model.py` |
| Does a Scope make the leak unrepresentable? | partly. `locked(path, timeout, body)` releases on return, failed effect and bug, and `do()` has no Acquire/Release overload, so the idiomatic program cannot leak. A raw `yield Acquire(...)` still type-checks (the mutants use it); closing that needs an architecture rule against yielding `Acquire` outside `locked`. Interruption (asyncio cancel) is not modelled | `test_model.py`, `pilot_mailbox.py` |
| Virtual time (TestClock)? | `SimLoop` is the simulation interpreter's core: the selector advances a virtual clock instead of sleeping, and the ready queue is shuffled by the seed, so it also explores interleavings | `sim.py`, `test_sim.py` |
| Defects out of the error channel? | yes: only `EffectFailedError` is an expected failure; any other exception propagates out of `explore` and `run` (and lands in `SimResult.raised` under simulation) | `test_a_bug_is_not_an_outcome` |

## TLA+ export

Not worth it now. The trace tree `explore` builds is a finite tree of effect names and responses: exporting it to TLA+
would give TLC a model it can check only for the same invariants `violations` already checks, on the same finite tree,
and loses the one thing TLA+ adds (an unbounded state space with fairness). It pays when the program has real shared state
across programs (the simulation's `World`) or liveness ("a taker eventually gets the message"); neither is modelled
in the pilot. Revisit when a second pilot needs liveness.

## Follow-ups (not done here)

- `explicit-any`: `Program` and `do` name `Any` for the send type; the package is not in `[tool.shelf-public-any]`.
- A stateful model (outcomes as a function of a `World`) to check "taken once" without the simulation.
- A second pilot on `any-lease` (more effects, a real race) before any consumer adopts the package.
