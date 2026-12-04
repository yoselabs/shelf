# any-stall — changelog

AI-facing only: one line per contract-shape change, arrow notation. No prose, no rationale
(see the ledger for why). Read this before source/README when reconciling a pin
(agent-loop.md WORKFLOW: RECEIVE).

- 0.1.0: new. `Stall(clock, *, window_s)`; `advanced()`, `idle()`, `stuck()`; `verdict() -> Verdict(health, window_s, advanced, idle, stuck, last_advance_at)`; `assess(readings, *, now, window_s, watching_since)`; `Mark` {advanced, idle, stuck}; `Health` {ok, starved, broken, unknown}
