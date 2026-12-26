# any-budget — changelog

AI-facing only: one line per contract-shape change, arrow notation. No prose, no rationale
(see the ledger for why). Read this before source/README when reconciling a pin
(agent-loop.md WORKFLOW: RECEIVE).

- 0.1.0: new. `Budget(ceiling, clock, rows=())`; `admit(run_id) -> Verdict` (before a turn), `record(run_id, amount: Decimal | None) -> Verdict` (after a turn), `spent(run_id)`, `rows`; `Ceiling(turn=None, run=None)`; `Rates(input, output, cached=None).price(input=, output=, cached=None) -> Decimal | None` (USD per million tokens, caller supplied); `Row(run_id, turn, amount, at)` with `to_json()`/`from_json()`; `Verdict(cause, run_id, turn, turn_spend, run_spend, ceiling)` with `.stop`; `Cause` {turn_ceiling, run_ceiling, unpriced}
- 0.2.0: added. `Budget.reserve(run_id, hold_id, cap=None) -> Grant(hold_id, run_id, amount, cause)` (amount = min(cap, turn ceiling, run ceiling - spent - open holds); unknown spend or no room → amount 0 + cause; same hold_id → same grant); `Budget.settle(hold_id, actual: Decimal | None) -> Verdict` (records the row, frees the hold; repeat → first verdict; unknown id → KeyError); `Budget.held(run_id)`; `Budget` is thread-safe. admit/record unchanged.
