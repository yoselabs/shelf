# Changelog

## 0.3.0

Nothing breaking: every addition is optional and keyword-only.

- `cas_update` / `Store.cas_update`: `key_col`/`key` may be equal-length sequences (composite key); new `where=` / `where_args=` add a caller-owned SQL condition (a phase, a token, `IS NULL`).
- `Schema.pinned_digest` (constructing the Schema raises `SchemaError` when `ddl` no longer matches), `Schema.ddl_digest`, `ddl_digest()`; `Schema.required_tables` (opt-in) refuses a same-version file missing a table `ddl` creates.
- `recorded_version(path)` reads a file's `user_version` read-only; raises `StoreUnavailable`.
- `StoreConnection` / `Store.connection(path)` / `StoreUnavailable`: a checked connection (`read()`, `write()`, `warm()`) mapping any sqlite error to one typed error.
- `busy_ms=` on `open_rw`, `open_ro`, `Store.open_rw/open_ro/shared_rw`; `DEFAULT_BUSY_MS`. `shared_rw` sets the wait on every call.
- `sqlite_store.testing`: `memory_connection(schema)` and `assert_ddl_pinned(schema, pins)`.
- New dependency `content-digest>=0.3` (the DDL digest).

## 0.2.0

- Breaking: `begin_immediate` is gone from `sqlite_store`; the one transaction helper is `sqlite_sidecar.transaction`
  (new dependency `sqlite-sidecar>=0.3`). `Store.begin_immediate` stays and wraps it.
- `quarantine` moves the `-wal`/`-shm` sidecars before the database through sqlite-sidecar's `move_aside`; names unchanged.
- The journal-mode retry reads the SQLite busy/locked result code, not the words "locked" in the message.

## Unreleased

- Unreleased: typing declarations ⇒ Python 3.12 annotations; generic subscriptions, call arguments and results unchanged.
- `Schema.read_from` (default None = `version`): the oldest version a read-only open accepts; it never upgrades, below it still raises `SchemaError` (writer has not upgraded).
- A read-only open re-reads `user_version` after seeing a non-empty `sqlite_master`, so a creator committing between the two reads no longer raises `SchemaError` v0.
- A read-only open of an empty, version-0 file (a writer is creating it) returns None like a missing file instead of
  raising `SchemaError`; a non-empty version-0 file still raises.

## 0.1.0

- Evict dead threads' shared writers on every request and register process-exit
  cleanup and fork handling once through a weak registry of connection caches.
- Cover quarantine/recreation across spawned processes, thread churn, atexit
  checkpointing and WAL/SHM cleanup on the last shared close with plain pytest.
- Record the promotion delivery and document the import-time POSIX requirement.
- Extract task-loop's generic SQLite file lifecycle into `Schema`, `Store`,
  `open_rw` and `open_ro`, with WAL, filesystem refusal and integrity caching.
- Reusable per-thread/process/file writers, immediate transactions, change counters,
  atomic ordered upgrades, explicit serialized quarantine and revision-guarded updates.
- Plain pytest contract tests; stdlib only, POSIX only, Python 3.12+.
