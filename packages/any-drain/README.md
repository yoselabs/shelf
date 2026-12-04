# any-drain

**Stop hand-rolling "stop taking new work, let the running work finish, then upgrade or restart".** A durable gate row, an admission hook for
[any-outbox](../any-outbox), and the loop that waits for running work, reconciles what a dead owner left behind, and reopens only on purpose.
Domain stays yours: which work exists, how an owner's liveness is probed, and whether an action happened.

**Default view:** `outbox.action(key, kind, owner, payload, admit=gate.admit)` around work; `Drain(gate, outbox, me, observe, world).drain()` to drain; `.restart()` at startup.

**Opt-ins:** `gate.admit_at(generation)` (a scheduler started before a drain cannot resume after it); `owners=` (running work that is not an outbox entry); `settle(kinds)` (startup reconciliation without a drain).

```python
from any_drain import Drain, Gate, Seen, gate_ddl
from any_outbox import Observed, Outbox, outbox_ddl
from sqlite_store import Schema, Store, StoreConnection

schema = Schema(version=1, ddl=outbox_ddl("action", ("push",)) + gate_ddl(), steps={}, name="app", revisioned=frozenset({"action"}))
con = Store(schema).open_rw(path)                     # a fixed connection: a shared writer is replaced silently when busy
outbox = Outbox(StoreConnection(lambda: con, schema.version), "action")
gate = Gate(outbox)

with outbox.action("push:main", "push", me, {"ref": "main"}, admit=gate.admit) as call:   # GateClosedError once draining
    git.push("main")

drain = Drain(gate, outbox, me, observe=lambda owner: Seen.ALIVE if alive(owner) else Seen.GONE, world=lambda entry: Observed.HAPPENED if git.has(entry.payload["ref"]) else Observed.ABSENT)
result = drain.drain()              # COMPLETE: idle verified; upgrade the schema once gate.drained()
boundary = drain.restart()          # a later call: re-checks idle and reopens at the next generation
```

- **Phases:** OPEN, DRAINING (new work refused, running work finishing), COMPLETE (idle verified). Only `restart` returns to OPEN, and it re-inspects first.
- **Never gone by guess:** `Seen.UNKNOWN` is its own answer. An unknown owner or an action the world cannot place ends the drain UNAVAILABLE with the fence kept.
- **A crash loses nothing:** the gate and every entry are rows. A restarted process opens its own connection, joins the request in force and reconciles.
- **Not here:** which owners exist, how liveness is probed (a process table, an `any-lease` probe), and the explanation shown to a human.
