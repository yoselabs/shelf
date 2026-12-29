# sqlite-resource

**Stop caring about aiosqlite's open/close plumbing.** A lazily-opened connection with
an internal lock, an idempotent close, and the async context-manager protocol — so the
app holds a resource and reads `.conn`, never the double-checked lazy-open dance.

```python
from pathlib import Path
from sqlite_resource import SqliteResource

async def apply_schema(conn):
    await conn.execute("CREATE TABLE IF NOT EXISTS kv (k TEXT PRIMARY KEY, v TEXT)")

res = SqliteResource(Path("~/.app/data.sqlite").expanduser(), on_open=apply_schema)

async with res:                       # opens once, applies pragmas + on_open
    await res.conn.execute("INSERT INTO kv VALUES ('a', '1')")
    await res.conn.commit()
# closed on exit; re-entering re-opens
```

- **Lazy** — no I/O until the first `ensure()` / `async with`. A process that never
  touches the DB never opens a connection.
- **Safe under races** — concurrent first-callers serialize on an internal lock;
  double-open and double-close are no-ops.
- **Domain-free** — schema and pragmas are caller-supplied (`on_open`, `pragmas`), so
  the primitive knows how to *manage a connection*, not what lives in it.

## Surface

- `SqliteResource(db_path, *, pragmas=("journal_mode=WAL",), on_open=None)`
- `await res.ensure() -> aiosqlite.Connection` — open on first call, idempotent
- `res.conn` — the open connection (raises if accessed before `ensure()`)
- `await res.close()` — idempotent
- `async with res:` — opens eagerly on enter, closes on exit

## With a schema (sqlite-store underneath)

```python
from sqlite_resource import SqliteResource
from sqlite_store import Schema

SCHEMA = Schema(version=1, ddl="CREATE TABLE note (id TEXT PRIMARY KEY, body TEXT, rev INTEGER NOT NULL DEFAULT 0);",
                steps={}, revisioned=frozenset({"note"}))

async with SqliteResource(path, schema=SCHEMA) as res:   # gated open: version, upgrade, WAL, integrity
    async with res.transaction() as conn:                # BEGIN IMMEDIATE .. COMMIT, one at a time
        await conn.execute("INSERT INTO note VALUES ('n', 'draft', 0)")
        await res.cas_update("note", "id", "n", 0, body="final")
    rows = await res.fetchall("SELECT id FROM note")     # waits for a running transaction

async with SqliteResource.read_only(path, SCHEMA) as reader: ...
```

There is one connection, owned by aiosqlite's worker thread, so a transaction excludes every other coroutine's statements
until it ends: do not `await` external work inside one. `transaction()` is not re-entrant; use the yielded connection inside it.
