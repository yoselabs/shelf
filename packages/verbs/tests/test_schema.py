"""The advertised MCP schema says only what its absence would not: a smaller tool list, the same behaviour."""

from __future__ import annotations

from typing import TYPE_CHECKING, cast

import verbs
from fastmcp import Client, FastMCP
from pydantic import BaseModel, ConfigDict

if TYPE_CHECKING:
    from collections.abc import Callable

    from fastmcp.tools import Tool


class Filter(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: str = "open"


class Tools:
    @verbs.read(open_world=False)
    async def find(self, text: str, limit: int | None = None, deep: bool = False, flt: Filter | None = None) -> str:
        """Find."""
        return f"{text}:{limit}:{deep}:{flt}"


def _app(*, shape: Callable[[Tool], Tool | None] | None = None) -> verbs.App:
    app = verbs.App("demo", version="1", shape=shape)
    app.include(Tools(), group=None)
    return app


async def _schema(app: verbs.App) -> dict[str, object]:
    return next(t for t in await (await app.server()).list_tools() if t.name == "find").parameters


async def test_null_false_and_open_object_are_not_advertised() -> None:
    schema = await _schema(_app())
    text = repr(schema)
    assert "'default': None" not in text
    assert "'default': False" not in text
    limit = cast("dict[str, object]", cast("dict[str, object]", schema["properties"])["limit"])
    assert {"type": "null"} not in cast("list[object]", limit.get("anyOf", []))
    assert limit["type"] == "integer"


async def test_extra_forbid_is_dropped_inside_an_argument_but_kept_on_the_tool() -> None:
    schema = await _schema(_app())
    assert schema["additionalProperties"] is False
    assert "additionalProperties" not in repr(schema["properties"])


async def test_the_function_still_takes_an_explicit_null_and_refuses_a_stray_key() -> None:
    async with Client(await _app().server()) as client:
        ok = await client.call_tool("find", {"text": "a", "limit": None})
        assert ok.content[0].text == "a:None:False:None"  # type: ignore[union-attr]
        bad = await client.call_tool("find", {"text": "a", "flt": {"nope": 1}}, raise_on_error=False)
        assert bad.is_error


async def test_the_api_keeps_the_full_schema() -> None:
    app = _app()
    spec = await verbs.document(_server_of_api(await app.tools(surface="api")))
    assert b'"default":null' in spec.replace(b" ", b"")


async def test_the_apps_shape_hook_may_reshape_each_tool() -> None:
    def shape(tool: Tool) -> Tool | None:
        return tool.model_copy(update={"description": "shaped"})

    tools = await (await _app(shape=shape).server()).list_tools()
    assert [t.description for t in tools] == ["shaped"]


def _server_of_api(tools: list[Tool]) -> FastMCP:
    server = FastMCP("x")
    for tool in tools:
        server.add_tool(tool)
    return server
