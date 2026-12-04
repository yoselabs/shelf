"""Server-sent-events framing for :mod:`event_bus.stream`, with no HTTP framework attached.

``frames`` yields text chunks; hand them to any streaming response (for example sse-starlette's ``EventSourceResponse`` or a
plain ``StreamingResponse(media_type=MEDIA_TYPE)``). The wire shape is one JSON object per message with a ``kind``:
``upsert`` (``key``, ``value``), ``gone`` (``key``), ``row`` (``row``), ``error`` (``error``) and ``resync``.
"""

from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass
from typing import TYPE_CHECKING

from event_bus.stream import Error, Event, Gone, Resync, Row, Subscription, Upsert

if TYPE_CHECKING:
    from collections.abc import AsyncIterator, Callable

MEDIA_TYPE = "text/event-stream"
OPEN = ": open\n\n"
PING = ": ping\n\n"


@dataclass(frozen=True)
class Wire:
    """How events become messages. ``encode`` turns a value json cannot write (a model, a dataclass) into one it can."""

    encode: Callable[[object], object] | None = None

    def message(self, event: Event) -> str:
        return "data: " + json.dumps(_body(event), default=self.encode) + "\n\n"


def _body(event: Event) -> dict[str, object]:
    match event:
        case Upsert(key, value):
            return {"kind": "upsert", "key": key, "value": value}
        case Gone(key):
            return {"kind": "gone", "key": key}
        case Row(row):
            return {"kind": "row", "row": row}
        case Error(text):
            return {"kind": "error", "error": text}
        case Resync():
            return {"kind": "resync"}


async def frames(subscription: Subscription, wire: Wire | None = None, *, ping: float = 15.0) -> AsyncIterator[str]:
    """``OPEN``, then each event as a message, a ``PING`` after ``ping`` seconds of silence; ends with the subscription."""
    wire = wire or Wire()
    yield OPEN
    while True:
        try:
            async with asyncio.timeout(ping):
                event = await subscription.get()
        except TimeoutError:
            yield PING
            continue
        if event is None:
            return
        yield wire.message(event)
