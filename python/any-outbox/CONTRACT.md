# any-outbox

Status: **candidate**. Shape: flexible. Protection is not yet earned by a live consumer.

`Outbox(db, table)` over a sqlite-store `StoreConnection`; the application's schema holds `outbox_ddl(table, kinds)` and lists the table in
`revisioned`. One row per `key`; `record` raises `IntentExistsError` for a repeat. Every write step is its own short transaction and raises
`InTransactionError` when the connection is already in one. `action` yields with no transaction open and records DONE (default), RELEASED or
UNCERTAIN as the body decides; an exception from the body leaves the entry PENDING.

`finish`, `release` and `uncertain` apply from PENDING at the entry's `rev`; `adopt` applies from PENDING or UNCERTAIN at its `rev` and
leaves it PENDING under the new owner. Each returns the new `Entry`, or `None` when another party moved the row first. `reconcile` adopts,
calls `world(entry) -> Observed` with no transaction open, then finishes (HAPPENED), releases (ABSENT) or marks UNCERTAIN (UNKNOWN).
`reconcile_pending(owner, world, abandoned)` visits UNCERTAIN entries and PENDING ones `abandoned` says are orphaned, and returns what stays unresolved.

`admit(con)` runs inside the intent transaction and refuses by raising; the transaction rolls back and nothing is recorded.
