"""The API is a view of the registry with the app's policy: guarded failures, per-verb cache, shaping, mounts."""

from __future__ import annotations

from typing import TYPE_CHECKING, override

import pytest
import verbs
from asgi_token_gate import StaticTokenGate
from fastmcp import Client, Context
from fastmcp.server.middleware import CallNext, Middleware, MiddlewareContext
from httpx import ASGITransport, AsyncClient
from starlette.applications import Starlette
from starlette.responses import PlainTextResponse
from starlette.routing import Route

if TYPE_CHECKING:
    from collections.abc import Callable

    from fastmcp.tools import Tool, ToolResult
    from mcp.types import CallToolRequestParams
    from starlette.types import ASGIApp

H = {"X-Token": "t"}


def _auth(inner: ASGIApp) -> ASGIApp:
    return StaticTokenGate(inner, "t", header="X-Token")


class Box:
    @verbs.read(open_world=False)
    async def get(self, key: str, secret: str | None = None) -> dict[str, str | None]:
        """Get."""
        return {"key": key, "secret": secret}

    @verbs.read(open_world=False, cache=False)
    async def health(self) -> dict[str, str]:
        """Health."""
        return {"ok": "yes"}

    @verbs.read(open_world=False)
    async def crash(self) -> str:
        """Crash."""
        msg = "secret path /etc"
        raise RuntimeError(msg)

    @verbs.read(open_world=False)
    async def ask(self, ctx: Context) -> str:
        """Ask."""
        await ctx.elicit("sure?", response_type=str)
        return "x"

    @verbs.write(destructive=False, idempotent=True, open_world=False)
    async def put(self, key: str) -> str:
        """Put."""
        return key


def _app(*, shape: Callable[[Tool], Tool | None] | None = None) -> verbs.App:
    app = verbs.App("box", version="1", shape=shape)
    app.include(Box(), group="box")
    return app


def _client(asgi: ASGIApp) -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=asgi), base_url="http://t")


async def test_an_untyped_failure_is_a_500_with_a_trace_id_and_no_text_never_a_501() -> None:
    async with _client(await _app().api(auth=_auth, etag=lambda: "r")) as http:
        reply = await http.get("/v1/crash", headers=H)
    body = reply.json()
    assert reply.status_code == 500
    assert body["code"] == "internal_error"
    assert "trace_id" in body["details"]
    assert "secret path" not in reply.text


async def test_an_unknown_argument_is_unknown_argument_on_the_api_as_on_mcp() -> None:
    async with _client(await _app().api(auth=_auth, etag=lambda: "r")) as http:
        reply = await http.post("/v1/get", json={"key": "k", "bogus": 1}, headers=H)
    body = reply.json()
    assert (reply.status_code, body["code"]) == (400, "unknown_argument")
    assert body["details"]["argument"] == "bogus"
    assert "key" in body["details"]["takes"]


async def test_a_verb_that_elicits_is_still_unavailable_on_the_api() -> None:
    async with _client(await _app().api(auth=_auth)) as http:
        reply = await http.get("/v1/ask", headers=H)
    assert (reply.status_code, reply.json()["code"]) == (501, "elicitation_unavailable")


async def test_a_verb_that_says_no_cache_gets_no_etag_and_never_a_304() -> None:
    async with _client(await _app().api(auth=_auth, etag=lambda: "r")) as http:
        cached = await http.get("/v1/get", params={"key": "a"}, headers=H)
        fresh = await http.get("/v1/health", headers=H)
        again = await http.get("/v1/health", headers=H | {"If-None-Match": cached.headers["etag"]})
    assert "etag" in cached.headers
    assert "etag" not in fresh.headers
    assert fresh.headers["cache-control"] == "no-store"
    assert again.status_code == 200


async def test_read_only_mounts_only_the_reads() -> None:
    async with _client(await _app().api(auth=_auth, read_only=True)) as http:
        assert (await http.post("/v1/put", json={"key": "a"}, headers=H)).status_code == 404
        assert (await http.get("/v1/get", params={"key": "a"}, headers=H)).status_code == 200


async def test_the_api_has_its_own_shape_and_its_own_server_middleware() -> None:
    seen: list[str] = []

    class Spy(Middleware):
        @override
        async def on_call_tool(
            self, context: MiddlewareContext[CallToolRequestParams], call_next: CallNext[CallToolRequestParams, ToolResult]
        ) -> ToolResult:
            seen.append(context.message.name)
            return await call_next(context)

    app = _app(shape=lambda t: verbs.drop_params(t, "secret") if t.name == "get" else t)
    api = await app.api(auth=_auth, shape=lambda t: t if t.name == "get" else None, middleware=[Spy()])
    async with _client(api) as http:
        got = await http.get("/v1/get", params={"key": "a", "secret": "x"}, headers=H)
        gone = await http.get("/v1/health", headers=H)
    assert got.status_code == 200
    assert got.json()["secret"] == "x"  # the API shape is its own: the MCP shape did not reach it
    assert gone.status_code == 404
    assert seen == ["get"]


async def test_a_prefix_and_a_fallback_app_compose_one_service() -> None:
    inner = Starlette(routes=[Route("/legacy", lambda _r: PlainTextResponse("old"))])
    api = await _app().api(auth=_auth, prefix="/api", fallback=inner)
    async with _client(api) as http:
        assert (await http.get("/api/get", params={"key": "a"}, headers=H)).status_code == 200
        assert (await http.get("/legacy", headers=H)).text == "old"
        spec = (await http.get("/openapi.json", headers=H)).json()
    assert "/api/get" in spec["paths"]


async def test_the_api_server_and_the_spec_bytes_are_reachable_without_http() -> None:
    app = _app()
    server = await app.api_server()
    async with Client(server) as client:
        assert {t.name for t in await client.list_tools()} >= {"get", "put"}
    assert b'"/v1/get"' in await app.openapi()


async def test_a_spoke_surface_is_an_app_declared_surface() -> None:
    class Spoke:
        @verbs.read(open_world=False, surfaces=("mcp", "spoke"))
        async def peek(self) -> int:
            """Peek."""
            return 1

    app = verbs.App("s", version="1", surfaces=("spoke",))
    app.include(Spoke(), group="s")
    assert [t.name for t in await app.tools(surface="spoke")] == ["peek"]


async def test_a_surface_the_app_did_not_declare_is_refused_at_build() -> None:
    class Odd:
        @verbs.read(open_world=False, surfaces=("mcp", "spoke"))
        async def peek(self) -> int:
            """Peek."""
            return 1

    app = verbs.App("s", version="1")
    app.include(Odd(), group="s")
    with pytest.raises(verbs.UnknownSurfaceError, match="spoke"):
        await app.tools()
