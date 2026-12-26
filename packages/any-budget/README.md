# any-budget

**Stop hand-writing "what did this run cost, and is it allowed to go on?".** A cost cap inside a CLI only detects overspend after the
turn that crossed it; a spend figure written to a scratch directory evaporates. This holds one row of spend per turn per run, and
judges each turn against a ceiling per turn and a ceiling per run. Stdlib only, no I/O, time is injected, no price is baked in.

Default view: `admit(run_id)` before a turn and `record(run_id, amount)` after it each return a `Verdict`; `verdict.stop` is true when
`verdict.cause` (a `Cause`) says why.
Opt-ins: a `Rates` to price a token count, `Row.to_json()` to store the ledger yourself.

```python
import time
from decimal import Decimal
from any_budget import Budget, Ceiling, Rates

budget = Budget(Ceiling(turn=Decimal("0.50"), run=Decimal("5")), time.time)
rates = Rates(input=Decimal("3"), output=Decimal("15"), cached=Decimal("0.3"))   # USD per million tokens: yours to supply

if (v := budget.admit("run-1")).stop:        # run ceiling already reached: do not start the turn
    ...
cost = rates.price(input=12_000, output=800, cached=9_000)   # or the harness's own total_cost_usd, as a Decimal
v = budget.record("run-1", cost)             # a row is kept either way
if v.stop:                                   # v.cause: TURN_CEILING, RUN_CEILING or UNPRICED
    ...
```

Unknown is not zero: pass `None` for a turn whose cost the harness did not report. The row is kept as unknown, `spent()` counts only
the known amounts, and the verdict is `Cause.UNPRICED` (stop) for that turn and every later `admit`, because a ceiling cannot judge a
run whose spend is partly missing. `Rates.price` returns `None` when input or output tokens are unknown; unknown cached tokens are
billed at the full input rate, so a price is never an underestimate.

Concurrent attempts under one ceiling: `reserve(run_id, hold_id, cap)` returns a `Grant` of min(cap, run ceiling − spent − open
holds) and holds it; `settle(hold_id, actual)` records the real cost and frees the rest (a second settle returns the first verdict;
`actual=None` is unknown spend). Unknown spend grants nothing. `Budget` is thread-safe, in one process: the hold ledger is memory, not
shared across processes.

This is a detector, not a bound: the turn that crosses the ceiling has already been paid for, so overspend is at most one turn.
For a hard bound inside the turn, hand `ceiling.turn` to the harness's own flag (claude `--max-budget-usd`).

`Budget` keeps its rows in memory; persist `Row.to_json()` where you like (an append-only log) and rebuild with
`Budget(ceiling, clock, rows=[Row.from_json(d) ...])`. Not [any-llm](../any-llm/README.md)'s cost guard (that refuses a disallowed
model before a call, no amounts), not [any-breaker](../any-breaker/README.md) (counts failures), not a token counter
(`any_agent.Summary.usage()` reports tokens; price them with `Rates`).
