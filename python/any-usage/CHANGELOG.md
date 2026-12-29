# any-usage — changelog

AI-facing only: one line per contract-shape change, arrow notation. No prose, no rationale
(see the ledger for why). Read this before source/README when reconciling a pin
(agent-loop.md WORKFLOW: RECEIVE).

- 0.1.0: new. `Ledger(path)`; `reserve(row) -> Row` (before a launch, state reserved, refuses a known attempt_id), `settle(row) -> Row` (same row again is a no-op, a different one raises `LedgerError`), `annotate(attempt_id, disposition) -> Row`, `read() -> tuple[Row, ...]` (fails closed with `LedgerError` path:line), `salvage() -> (rows, bad line numbers)`, `path`; `Row(attempt_id, at, license, model, state="reserved", provider, tier, model_id, effort, why, run, node, exhaustion, window, cli_version, disposition, resets_at, seconds, input, cached, output, reasoning, requests, incomplete, cost_usd, reserved_usd, on_credits)` with `to_json()`/`from_json()` (strict, unknown left out); `spent(rows, name, since) -> Spend(settled, reserved, unknown)` with `.total`; `report(rows) -> tuple[Line, ...]`, `Line(license, model, launches, done, on_credits, accepted, input, cached, output, requests, seconds, cost_usd, last_at)`; `LedgerError(ValueError)`
