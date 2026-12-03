"""The CLI tree and the API are views of the one registry: same names, same hints, same refusals."""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING, cast, override

import pytest
import verbs
from asgi_token_gate import StaticTokenGate
from fastmcp import Client
from fastmcp.server.middleware import Middleware
from fastmcp.tools import ToolResult
from httpx import ASGITransport, AsyncClient
from mcp.types import TextContent, ToolAnnotations

if TYPE_CHECKING:
    from collections.abc import Awaitable

    from fastmcp.server.middleware import CallNext, MiddlewareContext
    from mcp.types import CallToolRequestParams


class Notes:
    @verbs.read(open_world=False)
    async def get(self, note_id: str) -> str:
        """Read a note."""
        return note_id

    @verbs.write(destructive=True, idempotent=True, open_world=False, surfaces=("mcp", "cli"))
    async def drop(self, note_id: str) -> str:
        """Delete a note."""
        return note_id

    @verbs.write(destructive=False, idempotent=False, open_world=False, surfaces=("cli",), name="add_note")
    async def add(self, text: str) -> str:
        """Add a note."""
        return text


def _app() -> verbs.App:
    app = verbs.App("demo", version="1")
    app.include(Notes(), group="note")
    return app


async def test_cli_tree_is_group_then_verb_for_the_verbs_on_the_cli_surface() -> None:
    cli = await _app().cli()
    call = cli.parse(["note", "get", "--note-id", "7"])
    assert (call.name, call.kwargs) == ("get", {"note_id": "7"})
    assert await cast("Awaitable[object]", call.call()) == "7"
    assert cli.parse(["note", "add_note", "--text", "hi"]).name == "add_note"


async def test_cli_has_no_verb_that_is_off_the_cli_surface() -> None:
    app = verbs.App("demo", version="1")

    class Api:
        @verbs.read(open_world=False, surfaces=("api",))
        async def only_api(self) -> str:
            """Only on the API."""
            return "x"

    app.include(Api(), group=None)
    cli = await app.cli()
    with pytest.raises(SystemExit):
        cli.parse(["only_api"])


async def test_cli_refuses_a_registry_with_an_undeclared_tool() -> None:
    app = _app()

    @app.registry.tool
    def raw() -> str:
        return "x"

    with pytest.raises(verbs.UndeclaredToolError):
        await app.cli()


async def test_cli_help_lists_the_groups() -> None:
    cli = await _app().cli()
    assert "note" in cli.parser(prog="demo").format_help()


async def test_api_serves_only_the_api_surface_behind_the_auth_wrapper() -> None:
    app = _app()
    api = await app.api(auth=lambda inner: StaticTokenGate(inner, "secret", header="X-Token"))
    async with AsyncClient(transport=ASGITransport(app=api), base_url="http://t") as client:
        assert (await client.get("/v1/get", params={"note_id": "1"})).status_code == 401
        ok = await client.get("/v1/get", params={"note_id": "1"}, headers={"X-Token": "secret"})
        assert ok.status_code == 200
        gone = await client.post("/v1/drop", json={"note_id": "1"}, headers={"X-Token": "secret"})
        assert gone.status_code == 404  # drop is mcp+cli only


async def test_api_refuses_a_registry_with_an_undeclared_tool() -> None:
    app = _app()

    @app.registry.tool(annotations=ToolAnnotations(readOnlyHint=True))
    def half() -> str:
        return "x"

    with pytest.raises(verbs.UndeclaredToolError):
        await app.api(auth=lambda inner: inner)


async def test_surfaces_agree_on_names() -> None:
    app = _app()
    cli = await app.cli()
    assert {t.name for t in await app.tools(surface="cli")} == set(cli.names())


class _Tsv(Middleware):
    """Stand-in for a reply-shaping middleware (a2kay's TSV): whatever an app adds to the MCP server."""

    @override
    async def on_call_tool(
        self, context: MiddlewareContext[CallToolRequestParams], call_next: CallNext[CallToolRequestParams, ToolResult]
    ) -> ToolResult:
        await call_next(context)
        return ToolResult(content="id\tname\n1\tx")


class Rows:
    @verbs.read(open_world=False)
    async def rows(self) -> list[dict[str, str]]:
        """Rows."""
        return [{"id": "1", "name": "x"}]


async def test_what_an_app_adds_to_the_mcp_server_never_reaches_the_api() -> None:
    app = verbs.App("demo", version="1")
    app.include(Rows(), group=None)
    server = await app.server()
    server.add_middleware(_Tsv())
    async with Client(server) as client:
        assert (await client.call_tool("rows", {})).content[0].text == "id\tname\n1\tx"  # type: ignore[union-attr]
    api = await app.api(auth=lambda inner: inner)
    async with AsyncClient(transport=ASGITransport(app=api), base_url="http://t") as client:
        reply = await client.get("/v1/rows")
    assert reply.headers["content-type"].startswith("application/json")
    assert reply.json() == [{"id": "1", "name": "x"}]


async def test_server_of_an_apps_own_surface_keeps_registry_names_and_skips_the_agent_shape() -> None:
    class Spoke:
        @verbs.read(open_world=False, surfaces=("spoke",), name="note_get")
        async def get(self, note_id: str) -> str:
            """Read a note."""
            return note_id

    app = verbs.App("demo", version="1", surfaces=("spoke",), shape=lambda tool: tool.model_copy(update={"name": "renamed"}))
    app.include(Spoke(), group="note")
    server = await app.server(surface="spoke", name="demo-spoke")
    assert server.name == "demo-spoke"
    async with Client(server) as client:
        assert [t.name for t in await client.list_tools()] == ["note_get"]
        reply = await client.call_tool("note_get", {"note_id": "7"})
        assert isinstance(reply.content[0], TextContent)
        assert reply.content[0].text == "7"


def test_a_server_can_be_built_without_awaiting() -> None:
    app = _app()
    server = app.build_server()
    assert {t.name for t in asyncio.run(server.list_tools())} == {"get", "drop"}


async def test_group_of_a_registered_tool() -> None:
    by_name = {t.name: verbs.group_of(t) for t in await _app().tools()}
    assert by_name["get"] == "note"
    flat = verbs.App("demo", version="1")
    flat.include(Notes(), group=None)
    assert {verbs.group_of(t) for t in await flat.tools()} == {None}


def test_tools_can_be_listed_without_awaiting() -> None:
    assert {t.name for t in _app().build_tools(surface="cli")} == {"get", "drop", "add_note"}
