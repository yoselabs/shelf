# event-bus

**Stop rewriting the in-process publish/subscribe.** One typed event, synchronous delivery,
subscribers held strongly, and a release you cannot lose track of.

```python
from event_bus import EventBus

bus: EventBus[Change] = EventBus()
release = bus.subscribe(on_change)        # keep the handle: it is the contract
with bus.subscribed(lambda e: log(e)):    # or scope it; released on any exit
    bus.publish(Change(...))              # every subscriber, in order, now
release()                                  # idempotent
```

## What it knows

- **Strong references, on purpose.** blinker, the obvious library, holds receivers weakly by
  default: `subscribe(lambda e: ...)` or a bound method of an object nobody else keeps is
  collected at once and stops receiving, with no error. Missed events are the failure a
  caller cannot see; a held reference is one it can release.
- **The release is part of the API.** A dropped handle leaves the callback attached for the
  process lifetime, and a second start on the same bus delivers every event twice.
  `subscribed()` is the spelling that cannot forget.
- **Delivery iterates a snapshot**, so a subscriber may release itself mid-delivery.
- **A raising subscriber reaches the publisher** and stops delivery. Isolating failures is a
  subscriber's decision, not the bus's.

Not blinker: blinker is keyed by signal name and sender, carries an untyped `**kwargs`
payload and is weak by default. This is one event type, typed, strong. No
persistence, no topics. Stdlib only.

## Surface

| | |
|---|---|
| `EventBus[E]()` | an empty bus |
| `.subscribe(fn) -> release` | attach; `release()` is idempotent |
| `.subscribed(fn)` | context manager: attached for the block |
| `.publish(event)` | call every subscriber, in subscribe order, over a snapshot |
| `len(bus)` | live subscriptions |

## Async: poll, diff, publish (`event_bus.stream`)

For a read you cannot subscribe to (a board, a log tail): poll it while anyone listens and tell each listener only what changed.

```python
from event_bus.stream import Keyed, Snapshots, Tail, Together

hub = Snapshots(read_board_and_log, Together(Keyed(), Tail()), interval=2.0, max_subscribers=16, depth=256)
async with hub.subscribe() as sub:     # the first listener takes the baseline at once
    async for event in sub:            # Upsert | Gone | Row | Error | Resync
        ...
```

- First subscriber starts the poller and its baseline; the last one stops it and the baseline is forgotten.
- A read that raises is told once as `Error`, never shown stale; the next good read tells everyone `Resync` (reload).
- A listener whose queue is full is dropped (its iteration ends); it reconnects and reloads. Over `max_subscribers`: `TooManySubscribersError`.
- `Tail` tells identical rows apart by how often each stands in the tail (multiset), so two equal lines both arrive.
- `read` is async; wrap a blocking one in `asyncio.to_thread`. Values compared by `==`.

`event_bus.sse` frames those events for server-sent events with no framework attached: `frames(sub, Wire(encode), ping=15)` yields
`OPEN`, one `data: {"kind": ...}` message per event and a `PING` on silence; give it to any streaming response (sse-starlette
`EventSourceResponse`, Starlette `StreamingResponse(media_type=MEDIA_TYPE)`).
