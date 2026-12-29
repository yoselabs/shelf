# Changelog

## 0.3.0

Nothing breaking: every addition is optional.

- `SqliteResource(..., schema=, busy_ms=)`: with an sqlite-store `Schema` the open is sqlite-store's (schema gate, create, upgrade, WAL, integrity check), run inside aiosqlite's worker thread through its connector seam. A schema or storage problem raises `SchemaError` / `StoreUnavailable` from `ensure()`.
- `SqliteResource.read_only(path, schema)`: opens existing storage read-only; never creates a file or folder.
- `transaction()`: `BEGIN IMMEDIATE` to commit on the one connection, under a lock so coroutines never interleave; rolls back on any error including cancellation; a `sqlite3.DatabaseError` evicts the connection so the next use reopens it.
- `fetchone` / `fetchall`: wait for a running transaction, so never read uncommitted rows.
- `cas_update(table, key_col, key, rev, where=, where_args=, **cols)`: sqlite-store's own statement builder (composite key, extra condition) run on the async connection.
- `pragmas` defaults to `journal_mode=WAL` without a schema and to none with one.
- New dependencies `sqlite-store>=0.3` and `sqlite-sidecar>=0.3`; `StoreUnavailable` is re-exported.

## 0.2.0

- Opening the database makes its parent folder in a worker thread (`asyncio.to_thread`), no longer on the event loop. No API change.
