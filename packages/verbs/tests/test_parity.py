"""One fixture app: MCP, CLI and API agree on names, hints, flags and refusals (the sameness the package exists for)."""

from __future__ import annotations

from typing import TYPE_CHECKING, Annotated

import verbs
from a2effect.errors import InputError
from asgi_gate import StaticTokenGate
from fastmcp import Client
from httpx import ASGITransport, AsyncClient
from pydantic import Field

if TYPE_CHECKING:
    import pytest


class MissingError(InputError):
    kind = "input"
    code = "missing"
    http_status = 404


class Shelf:
    @verbs.read(open_world=False, title="Look up")
    async def lookup(self, key: Annotated[str, Field(description="the key")], limit: int = 5) -> dict[str, object]:
        """Look a key up."""
        if key == "none":
            msg = "no such key"
            raise MissingError(msg, hint="try another")
        return {"key": key, "limit": limit}

    @verbs.write(destructive=False, idempotent=True, open_world=False, surfaces=("mcp", "cli"))
    async def store(self, key: str) -> str:
        """Store a key."""
        return key


def _app() -> verbs.App:
    app = verbs.App("shelf", version="1")
    app.include(Shelf(), group="shelf")
    return app


async def test_the_three_surfaces_list_the_same_tools_with_the_same_hints() -> None:
    app = _app()
    on_mcp = {t.name: t.annotations for t in await (await app.server()).list_tools()}
    on_cli = {t.name: t.annotations for t in await app.tools(surface="cli")}
    on_api = {t.name: t.annotations for t in await app.tools(surface="api")}
    assert set(on_api) == {"lookup"}
    assert set(on_mcp) == set(on_cli) == {"lookup", "store"}
    for name, hints in on_api.items():
        assert hints == on_mcp[name] == on_cli[name]


async def test_the_cli_flags_are_the_mcp_arguments() -> None:
    app = _app()
    cli = await app.cli()
    properties = next(t for t in await (await app.server()).list_tools() if t.name == "lookup").parameters["properties"]
    flags = {s.dest for s in cli.groups["shelf"].specs("lookup")}
    assert flags == set(properties)


async def test_one_refusal_has_one_code_on_every_surface() -> None:
    app = _app()
    async with Client(await app.server()) as client:
        reply = await client.call_tool("lookup", {"key": "none"}, raise_on_error=False)
    mcp = (reply.structured_content or {}).get("error", {})
    api = await app.api(auth=lambda inner: StaticTokenGate(inner, "t", header="X-Token"))
    async with AsyncClient(transport=ASGITransport(app=api), base_url="http://t") as client:
        http = await client.get("/v1/lookup", params={"key": "none"}, headers={"X-Token": "t"})
    assert (mcp["code"], mcp["hint"]) == ("missing", "try another")
    assert http.status_code == 404
    assert http.json()["code"] == "missing"


async def test_the_cli_exits_with_the_errors_exit_code_and_prints_its_message(capsys: pytest.CaptureFixture[str]) -> None:
    cli = await _app().cli()
    assert await cli.run(["shelf", "lookup", "--key", "ok"]) == 0
    assert '"key":"ok"' in capsys.readouterr().out
    assert await cli.run(["shelf", "lookup", "--key", "none"]) == 2
    err = capsys.readouterr().err
    assert "no such key" in err
    assert "Hint: try another" in err


async def test_an_untyped_failure_in_the_cli_is_a_defect_with_a_trace_id_and_exit_1(capsys: pytest.CaptureFixture[str]) -> None:
    app = verbs.App("shelf", version="1")

    class Boom:
        @verbs.read(open_world=False)
        async def boom(self) -> str:
            """Crash."""
            msg = "secret path"
            raise RuntimeError(msg)

    app.include(Boom(), group=None)
    assert await (await app.cli()).run(["boom"]) == 1
    err = capsys.readouterr().err
    assert "trace_id" in err
    assert "secret" not in err


async def test_the_openapi_document_tags_each_operation_with_its_group() -> None:
    api = await _app().api(auth=lambda inner: StaticTokenGate(inner, "t", header="X-Token"))
    async with AsyncClient(transport=ASGITransport(app=api), base_url="http://t") as client:
        spec = (await client.get("/openapi.json", headers={"X-Token": "t"})).json()
    assert spec["paths"]["/v1/lookup"]["get"]["tags"] == ["shelf"]
    assert spec["paths"]["/v1/lookup"]["post"]["tags"] == ["shelf"]


async def test_a_cli_refuses_a_guess_and_a_repeat_while_mcp_takes_the_full_argument(capsys: pytest.CaptureFixture[str]) -> None:
    app = _app()
    cli = await app.cli()
    assert await cli.run(["shelf", "lookup", "--key", "a", "--lim", "2"], prog="t") == 2
    assert await cli.run(["shelf", "lookup", "--key", "a", "--limit", "1", "--limit", "2"], prog="t") == 2
    assert "--limit was given twice" in capsys.readouterr().err
    assert await cli.run(["shelf", "lookup", "--key", "a", "--limit", "2"], prog="t") == 0
    async with Client(await app.server()) as client:
        reply = await client.call_tool("lookup", {"key": "a", "limit": 2})
    assert reply.data == {"key": "a", "limit": 2}
