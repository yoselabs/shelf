# any-outbox: changelog

AI-facing only: one line per contract-shape change, arrow notation.

- 0.1.0: first release: `outbox_ddl(table, kinds)`, `Outbox(StoreConnection, table)` (`record`, `action`, `get`, `pending`, `finish`, `release`, `uncertain`, `adopt`, `reconcile`, `reconcile_pending`), `unfinished(con, table)`, `Entry`, `State`, `Observed`, `any_outbox.testing` (`assert_outside_transaction`, `assert_no_write_lock`, `calls_inside_transactions`)
