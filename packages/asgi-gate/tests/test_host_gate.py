"""The local-host gate (moved from task-loop tests/cli/test_dash_server.py, the DNS-rebinding test)."""

from __future__ import annotations

import asyncio
import json
from ipaddress import IPv4Address, IPv6Address
from typing import TYPE_CHECKING

import httpx
from asgi_gate import HostGate, local_hosts

if TYPE_CHECKING:
    from asgi_gate import Receive, Scope, Send

_PORT = 8080


class _Recorder:
    def __init__(self) -> None:
        self.scopes: list[str] = []

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        del receive
        self.scopes.append(str(scope["type"]))
        if scope["type"] == "http":
            await send({"type": "http.response.start", "status": 200, "headers": []})
            await send({"type": "http.response.body", "body": b"ok"})


def _get(app: HostGate, path: str, host: str | None) -> httpx.Response:
    async def call() -> httpx.Response:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://gate") as client:
            request = client.build_request("GET", path)
            if host is None:
                del request.headers["host"]
            else:
                request.headers["host"] = host
            return await client.send(request)

    return asyncio.run(call())


def test_only_a_request_addressed_to_the_local_server_is_answered() -> None:
    inner = _Recorder()
    app = HostGate(inner, local_hosts(IPv4Address("127.0.0.1"), _PORT))
    assert _get(app, "/api/board", f"localhost:{_PORT}").status_code == 200
    assert _get(app, "/", f"127.0.0.1:{_PORT}").status_code == 200
    reached = len(inner.scopes)
    for host in ("evil.example", f"evil.example:{_PORT}", "127.0.0.1", f"127.0.0.1:{_PORT + 1}", "localhost.evil.example", None):
        denied = _get(app, "/api/board", host)
        assert denied.status_code == 403, host
        assert json.loads(denied.content) == {"error": "forbidden_host"}
    assert len(inner.scopes) == reached


def test_local_hosts_name_the_literal_localhost_and_loopback_with_the_port() -> None:
    assert local_hosts(IPv4Address("127.0.0.1"), _PORT) == {"127.0.0.1:8080", "localhost:8080"}
    assert local_hosts(IPv6Address("::1"), _PORT) == {"127.0.0.1:8080", "localhost:8080", "[::1]:8080"}


def test_a_non_http_scope_passes_through_and_the_deny_message_is_yours() -> None:
    inner = _Recorder()
    app = HostGate(inner, {"a:1"}, deny_message="nope")
    asyncio.run(app({"type": "lifespan"}, _no_receive, _no_send))
    assert inner.scopes == ["lifespan"]
    assert json.loads(_get(app, "/", "b:1").content) == {"error": "nope"}


async def _no_receive() -> dict[str, object]:
    return {}


async def _no_send(message: object) -> None:
    del message
