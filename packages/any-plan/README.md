# any-plan

Stop trusting a function's body to do the right thing on its failure path. A program is a generator that yields typed
effects; its declared yield type is its effect row, so the type checker rejects an effect the program did not declare,
and the same program runs three ways: for real, under a model that enumerates every outcome of every effect and checks
an invariant on each path, and under a seeded simulation with a virtual clock.

Default view: `run(program)` performs it for real; `explore(make)` lists every path with the effects each took and what it returned.
Opt-ins: `outcomes=` to `explore` (which responses each effect may give), `fault_rate` and `max_latency` on the simulation `World`.

```python
from any_plan import Acquire, Program, Release, Run, do, explore, locked, run, violations, balanced_locks

def build(lock: Path) -> Program[Acquire | Run | Release, int]:
    def body() -> Program[Run, int]:
        return (yield from do(Run(("make",), 600.0)))   # Run has no form without a timeout
    return (yield from locked(lock, 30.0, body))        # released on every path

run(build(lock))                                        # really: process-lock + stream-proc
violations(explore(lambda: build(lock)), [balanced_locks])  # every outcome of every effect: [] or the failing path
```

| call | job |
|---|---|
| `Read`, `Write`, `Unlink`, `Acquire(path, timeout)`, `Release`, `Run(argv, timeout)`, `Sleep` | the effects; `Acquire` and `Run` require a positive finite timeout |
| `do(effect)` | `yield from do(Read(p))`: yield the effect, get its typed response (`bytes \| None`, `int`, ...) |
| `Program[E, R]` | the type of a program: yields only the effects `E`, returns `R` |
| `Eff[A, E, R]` | `Program[R, A \| E]`: success `A`, expected errors `E` (a flat union returned, narrowed with `match`), requirements `R` |
| `locked(path, timeout, body)` | hold a lock around `body()`; the release is on every path. `do()` has no Acquire/Release overload |
| `run(program)` | the real interpreter; a failed effect is thrown into the program as `EffectFailedError`; a lock still held at the end is released and raised |
| `explore(make, outcomes=)` | the model interpreter: every path under every response in `outcomes`, `FAIL` meaning the effect fails; capped by `max_paths`, `max_depth` |
| `balanced_locks`, `locked_effects`, `violations(outcomes, invariants)` | invariants over a path, and the paths that break them |
| `simulate(programs, World, seed)` | programs as asyncio tasks on a seeded loop, virtual clock, latency and faults; same seed, same run |

Cost and verdict: [docs/research/plan-as-data/verdict.md](../../docs/research/plan-as-data/verdict.md).
