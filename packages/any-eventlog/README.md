# any-eventlog

**Stop storing a state field and keeping it in step with a history.** The log is the truth; the state is a fold
over it, with one declared reducer per event kind.

Default view: `state()`, the fold of every event in `(ts, event_id)` order.

Opt-ins: none; the caller supplies the kinds enum, one reducer per kind and the initial state.

```python
from enum import StrEnum
from any_eventlog import Event, EventLog

class Kind(StrEnum):
    OPENED = "opened"
    CLOSED = "closed"

def opened(state: str, event: Event[Kind]) -> str:
    if state != "":
        raise ValueError("opened twice")
    return "open"

def closed(state: str, event: Event[Kind]) -> str:
    if state != "open":
        raise ValueError(f"cannot close from {state!r}")
    return "closed"

log = EventLog(path, Kind, {Kind.OPENED: opened, Kind.CLOSED: closed}, initial="")
log.append(Event("e1", "2026-12-04T09:00:00Z", "alice", Kind.OPENED, {}))
log.state()      # "open"
log.events()     # the events in fold order
```

## Rules

- **Declared kinds.** `reducers` names every member of the enum and nothing else, or construction raises `ValueError`.
  A line whose kind is not in the enum fails the read with `EventLogError`.
- **Loud.** A malformed line, a missing field, two lines with one `event_id` and different content, or a reducer
  that refuses (`ValueError`) fails the read, carrying the file and the byte offset. Nothing is skipped.
- **Order-deterministic.** Events fold in `(ts, event_id)` order, never file order; an exact duplicate line is dropped.
  So appended lines interleaved by a git merge (`merge=union`) or duplicated fold to the same state.
- **Crash-torn tail.** A last line without its newline is not an event; reads ignore it and the next `append`
  cuts it off before writing. Concurrent appenders use `jsonl-log`'s single `O_APPEND` write (local filesystem only).
- **Storage.** JSON lines, one event per line (`event_id`, `ts`, `actor`, `kind`, `data`), read whole each time:
  for one entity's history, not a firehose. There is no snapshot and no rotation.
