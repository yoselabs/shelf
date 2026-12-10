"""ResponseOnceMiddleware: a late second response and the closed-stream error after it are dropped (moved from a2kay)."""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

import pytest
from asgi_gate import ResponseOnceMiddleware

if TYPE_CHECKING:
    from collections.abc import MutableMapping

    from asgi_gate import Receive, Scope, Send


class ClosedResourceError(Exception):
    """Stands in for anyio's: the middleware matches the class by name, so asgi-gate imports no anyio."""


class _SubClosedResourceError(ClosedResourceError):
    pass


async def _never() -> MutableMapping[str, object]:
    raise AssertionError


def _run(app: object, scope: Scope) -> list[str]:
    sent: list[str] = []

    async def record(message: MutableMapping[str, object]) -> None:
        sent.append(f"{message['type']}:{message.get('status', message.get('body'))}")

    asyncio.run(ResponseOnceMiddleware(app)(scope, _never, record))  # type: ignore[arg-type]
    return sent


def test_a_second_response_and_the_closed_stream_error_after_the_first_are_dropped() -> None:
    async def late_failure(scope: Scope, receive: Receive, send: Send) -> None:
        await send({"type": "http.response.start", "status": 202, "headers": []})
        await send({"type": "http.response.body", "body": b""})
        await send({"type": "http.response.start", "status": 500, "headers": []})
        await send({"type": "http.response.body", "body": b"boom"})
        raise _SubClosedResourceError

    assert _run(late_failure, {"type": "http"}) == ["http.response.start:202", "http.response.body:b''"]


def test_the_closed_stream_error_before_any_response_is_the_callers_to_see() -> None:
    async def early_failure(scope: Scope, receive: Receive, send: Send) -> None:
        raise ClosedResourceError

    with pytest.raises(ClosedResourceError):
        _run(early_failure, {"type": "http"})


def test_another_error_after_the_response_passes_through() -> None:
    async def other(scope: Scope, receive: Receive, send: Send) -> None:
        await send({"type": "http.response.start", "status": 200, "headers": []})
        msg = "real"
        raise ValueError(msg)

    with pytest.raises(ValueError, match="real"):
        _run(other, {"type": "http"})


def test_a_non_http_scope_passes_straight_through() -> None:
    seen: list[str] = []

    async def lifespan(scope: Scope, receive: Receive, send: Send) -> None:
        seen.append(str(scope["type"]))

    assert _run(lifespan, {"type": "lifespan"}) == []
    assert seen == ["lifespan"]
