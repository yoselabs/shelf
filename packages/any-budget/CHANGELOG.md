# any-budget — changelog

AI-facing only: one line per contract-shape change, arrow notation. No prose, no rationale
(see the ledger for why). Read this before source/README when reconciling a pin
(agent-loop.md WORKFLOW: RECEIVE).

- 0.1.0: new. `Budget(ceiling, clock, rows=())`; `admit(run_id) -> Verdict` (before a turn), `record(run_id, amount: Decimal | None) -> Verdict` (after a turn), `spent(run_id)`, `rows`; `Ceiling(turn=None, run=None)`; `Rates(input, output, cached=None).price(input=, output=, cached=None) -> Decimal | None` (USD per million tokens, caller supplied); `Row(run_id, turn, amount, at)` with `to_json()`/`from_json()`; `Verdict(cause, run_id, turn, turn_spend, run_spend, ceiling)` with `.stop`; `Cause` {turn_ceiling, run_ceiling, unpriced}
