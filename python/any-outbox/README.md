# any-outbox

**Stop hand-rolling the intent row, the result row and the crash recovery between them.** Record that you are about to act in one short
transaction, act with no transaction open, record what happened in a second, and after a crash adopt each unfinished entry by one
compare-and-swap and ask the world whether it happened. The package keeps the table and the three steps; the world, its probes and the
owner's liveness stay yours.

**Default view:** `with outbox.action(key, kind, owner, payload) as call:` around the external action; `outbox.reconcile_pending(me, world, abandoned)` at startup.

**Opt-ins:** `admit=` (a callback inside the intent transaction that refuses by raising: a drain gate, a fence); `outbox_ddl(table, kinds)` (a CHECK over your kinds); `any_outbox.testing` (the transaction-boundary proofs).

```python
from any_outbox import Observed, Outbox, outbox_ddl
from sqlite_store import Schema, Store

schema = Schema(version=1, ddl=outbox_ddl("action", ("push",)), steps={}, name="app", revisioned=frozenset({"action"}))
store = Store(schema)
outbox = Outbox(store.connection(path), "action")

with outbox.action("push:main:abc", "push", owner=me, payload={"ref": "main"}) as call:   # intent committed here
    git.push("main")                                                                        # no transaction open
    call.finish({"sha": "abc"})                                                              # result committed on exit

def world(entry):                                       # after a crash: does the ref exist?
    return Observed.HAPPENED if git.has(entry.payload["ref"]) else Observed.ABSENT   # or UNKNOWN

still_open = outbox.reconcile_pending(me, world, abandoned=lambda e: not alive(e.owner))
```

- **Row:** `key`, `kind` (your StrEnum's value), `state`, `owner` (your text), `payload` and `result` (JSON), `rev`. States: PENDING (owner acting),
  UNCERTAIN (the world could not say), DONE (it happened), RELEASED (it did not). Put your own columns in a table beside it.
- **One owner of the outcome:** `finish`, `release` and `uncertain` succeed only from PENDING at the `rev` you read; `adopt` swaps owner and rev,
  so of two reconcilers one wins and the other gets `None`. A body that raises leaves PENDING: its owner may be dead.
- **The boundary is structural:** `record`, `adopt`, `finish` and the rest raise `InTransactionError` when the connection `StoreConnection.connect`
  returns is already in a transaction (it would nest as a savepoint and the intent would not be durable), and `action` and `reconcile` check
  again before your code runs. A `Store.connection` (shared writer) cannot see an enclosing transaction: sqlite-store replaces a busy
  shared writer with a new connection, so use a fixed connection (`StoreConnection(lambda: con, ...)`) where nesting is possible.
  `any_outbox.testing` proves it from the outside: `assert_no_write_lock` inside a fake action, and `calls_inside_transactions` over source.
- **Not here:** retries (adopt, then ask the world), the drain gate (use `admit=` and `unfinished(con, table)` from your own transaction),
  an async variant (sqlite-resource has no transaction helper).
