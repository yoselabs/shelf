# any-drain

Status: **candidate**. Shape: flexible. Protection is not yet earned by a live consumer.

`gate_ddl(table)` is one singleton row `(generation, phase)`; the application's schema includes it beside `outbox_ddl`. `Gate(outbox, table)` shares the outbox's
connection. `gate.admit(con)` (and `admit_at(generation)`) is the `admit=` callback of `Outbox.record` and `Outbox.action`: it reads the row inside the intent
transaction and raises `GateClosedError` unless the phase is OPEN, so nothing is recorded behind a closed gate.

`request` (OPEN to DRAINING at generation+1; a request in force is joined), `complete(generation)` (to COMPLETE, only at that generation with no PENDING or
UNCERTAIN outbox entry, checked in the same transaction) and `reopen(expected)` (COMPLETE to OPEN at generation+1, same checks) each return `False` or `None` when
refused. `drained()` is the question a schema-changing upgrade asks.

`Drain(...).drain()` requests, then polls `inspect` until `COMPLETE`: entries of owners `observe` says are GONE, and UNCERTAIN ones, are reconciled through
`Outbox.reconcile` (the application's `world` answers); a live owner means WAITING; an UNKNOWN owner or an unplaceable action means UNAVAILABLE and the fence stays.
`restart()` finishes a DRAINING boundary (without reopening), or re-inspects a COMPLETE one and reopens it. `settle(kinds)` is startup reconciliation with no drain.
An interrupt propagates and leaves the fence; the next `drain` joins the same request. Storage failure returns UNAVAILABLE with the error as `Result.error`.
