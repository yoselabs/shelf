"""SSE framing: the wire shape of every event, the open and ping comments."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass

from event_bus.sse import OPEN, PING, Wire, frames
from event_bus.stream import Error, Gone, Keyed, Resync, Row, Snapshots, Subscription, Upsert


@dataclass(frozen=True)
class Card:
    id: str


def test_every_event_is_one_json_message_with_a_kind() -> None:
    wire = Wire(encode=lambda value: asdict(value) if isinstance(value, Card) else str(value))
    sent = [wire.message(e) for e in (Upsert("a", Card("a")), Gone("a"), Row("line"), Error("down"), Resync())]
    assert all(m.startswith("data: ") and m.endswith("\n\n") for m in sent)
    assert [json.loads(m[6:]) for m in sent] == [
        {"kind": "upsert", "key": "a", "value": {"id": "a"}},
        {"kind": "gone", "key": "a"},
        {"kind": "row", "row": "line"},
        {"kind": "error", "error": "down"},
        {"kind": "resync"},
    ]


async def test_a_stream_opens_pings_on_silence_and_ends_when_the_subscriber_is_dropped() -> None:
    source = {"a": 0}

    async def read() -> dict[str, int]:
        return source

    hub = Snapshots(read, Keyed(), interval=3600, depth=1)
    async with hub.subscribe() as sub:
        stream = frames(sub, ping=0.01)
        assert await anext(stream) == OPEN
        assert await anext(stream) == PING
        for n in (1, 2):  # the second change overflows a depth of one: the subscriber is dropped
            source = {"a": n}
            await hub.poll()
        assert sub.dropped
        assert [chunk async for chunk in stream] == []
