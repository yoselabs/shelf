# any-usage

**Stop hand-writing "what did every agent launch use, and what is still owed?".** A usage file appended after the launch loses the
launch that crashed; a reader that skips a damaged line silently lowers the spend. This is an append-only ledger, one JSON line per
record in a file you name: a reservation written before the launch, the settled row after it, the gate's verdict as its own line.
Stdlib only, POSIX only, time is an argument, no price is baked in.

Default view: `Ledger(path).reserve(row)` before a launch, `settle(row)` after it, `read()` for one `Row` per attempt.
Opt-ins: `annotate(attempt_id, disposition)` for the gate's verdict, `spent(rows, name, since)` for the spend of a period,
`report(rows)` for a line per license and model, `salvage()` for a display or a repair tool.

```python
from dataclasses import replace
from decimal import Decimal
from pathlib import Path
from any_usage import Ledger, Row, report, spent

ledger = Ledger(Path("usage.jsonl"))  # yours to place, see below
row = Row("attempt-1", at=1_700_000_000.0, license="team", model="smart", reserved_usd=Decimal("2"))
ledger.reserve(row)  # before the launch: a crash keeps the 2 as spend
ledger.settle(replace(row, state="done", input=12_000, output=800, seconds=41.5, cost_usd=Decimal("0.31")))
ledger.annotate("attempt-1", "accepted")  # the gate's verdict, its own line

rows = ledger.read()  # one Row per attempt, in order of first appearance
spend = spent(rows, "team", since=1_699_000_000.0)  # Spend(settled, reserved, unknown), spend.total
lines = report(rows)  # per (license, model): launches, done, sums, last_at
```

- Unknown is `None`, never zero: a count the harness did not report is left out of the line, and a sum in `report` is `None` when
  any launch in the group left that count out.
- `reserve` refuses an attempt already in the ledger. `settle` is allowed without a reservation; settling an attempt again with the
  same row writes nothing, with a different row raises `LedgerError` (conflicting attempt evidence).
- `annotate` needs a settled attempt: an unknown one raises `KeyError`, a reserved one is refused.
- `read` fails closed: a line that is not JSON, not an object or not a valid record, a torn last line included, raises `LedgerError`
  naming the path and the line number, and every write refuses the same file. `salvage` returns the rows it can fold and the numbers
  of the lines it skipped.
- `spent`: an unsettled reservation counts as reserved whatever the period (unsettled work can still spend after a reset); a settled
  row with no cost, or with state `unknown`, counts in `unknown` and keeps its reservation; any other settled row adds its cost when
  `at >= since`. A caller that admits work should refuse while `unknown` is not zero.
- Writes append one line under an exclusive `flock` held across the check and the append, so two processes cannot reserve one
  attempt. The file is created with mode `0o600`, its folder with `0o700`, a symlink is refused, an existing line is never rewritten.
- `Row.from_json` is strict: an unknown key, a wrong type, a boolean where a number belongs or a number that is not finite raises
  `ValueError`. Amounts are stored as decimal strings.

Keep the file outside the repository, in the owner's state folder, for example `app_dirs.state_dir("yourapp") / "usage.jsonl"`
([app-dirs](../app-dirs/README.md)); this package imports nothing and takes whatever path you give it.

Not [any-budget](../any-budget/README.md) (judges spend against a ceiling per turn and per run, in memory), not
[any-route](../any-route/README.md) (decides which license or model is closed from these rows:
`closed([r.to_json() for r in rows], now)`), not [any-agent](../any-agent/README.md) (runs the harness and produces the facts a row
holds). No dollar ceiling, no routing and no clock live here.
