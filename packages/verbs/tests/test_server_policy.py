"""The MCP server is built from the registry with the app's policy: wire, hooks, kwargs, shaping, clean advertised list."""

from __future__ import annotations

from typing import TYPE_CHECKING, TypedDict, cast, override

import pytest
import verbs
from a2effect import UnexpectedDefect
from a2effect.errors import InputError
from fastmcp import Client, FastMCP
from fastmcp.server.middleware import CallNext, Middleware, MiddlewareContext

if TYPE_CHECKING:
    from collections.abc import Callable

    from fastmcp.client.client import CallToolResult
    from fastmcp.tools import FunctionTool, Tool, ToolResult
    from mcp.types import CallToolRequestParams


class GoneError(InputError):
    kind = "input"
    code = "gone"
    http_status = 410


class Shelf:
    @verbs.read(open_world=False, title="Look up")
    async def lookup(self, key: str, limit: int = 5, secret: str | None = None) -> dict[str, object]:
        """Look a key up.

        Over two lines.
        """
        if key == "boom":
            msg = "disk path /secret"
            raise RuntimeError(msg)
        return {"key": key, "limit": limit, "secret": secret}


def _structured(result: CallToolResult) -> dict[str, object]:
    assert result.structured_content is not None
    return result.structured_content


class Envelope(TypedDict):
    code: str
    message: str
    hint: str
    details: dict[str, object]


def _error(result: CallToolResult) -> Envelope:
    return cast("Envelope", _structured(result)["error"])


def _text(result: CallToolResult) -> str:
    return str(getattr(result.content[0], "text", ""))


def _app(
    *,
    hint_for: Callable[[str, str], str | None] | None = None,
    shape: Callable[[Tool], Tool | None] | None = None,
    wire: verbs.ErrorWire | None = None,
) -> verbs.App:
    app = verbs.App("shelf", version="1", hint_for=hint_for, shape=shape, wire=wire)
    app.include(Shelf(), group="shelf")
    return app


async def _call(server: FastMCP, name: str, args: dict[str, object]) -> CallToolResult:
    async with Client(server) as client:
        return await client.call_tool(name, args, raise_on_error=False)


async def test_the_advertised_tool_has_no_internal_tags_and_a_one_line_description() -> None:
    server = await _app().server()
    async with Client(server) as client:
        (tool,) = await client.list_tools()
    assert not (tool.meta or {}).get("fastmcp", {}).get("tags")
    assert "\n" not in (tool.description or "")
    assert tool.annotations is not None
    assert tool.annotations.title == "Look up"


async def test_a_consumers_own_tag_stays_on_the_advertised_tool() -> None:
    app = _app(shape=lambda t: t.model_copy(update={"tags": {*t.tags, "mine"}}))
    async with Client(await app.server()) as client:
        (tool,) = await client.list_tools()
    assert (tool.meta or {})["fastmcp"]["tags"] == ["mine"]


async def test_fastmcp_keywords_reach_the_server_so_an_app_has_a_lifespan() -> None:
    events: list[str] = []

    class Lifespan:
        def __init__(self, _server: FastMCP) -> None:
            pass

        async def __aenter__(self) -> None:
            events.append("up")

        async def __aexit__(self, *_: object) -> None:
            events.append("down")

    async with Client(await _app().server(lifespan=Lifespan)) as client:
        await client.list_tools()
    assert events == ["up", "down"]


async def test_the_apps_wire_decides_trace_id_logger_and_defect_text() -> None:
    seen: list[str] = []

    def trace(_exc: BaseException) -> str:
        seen.append("t")
        return "T-1"

    wire = verbs.ErrorWire(UnexpectedDefect, trace_id=trace, defect_message=lambda exc, tid: f"{tid}: {exc}")
    app = _app(wire=wire)
    assert app.wire is wire
    reply = await _call(await app.server(), "lookup", {"key": "boom"})
    error = _error(reply)
    assert error["details"]["trace_id"] == "T-1"
    assert "disk path /secret" in error["message"]
    assert seen == ["t"]


async def test_a_typed_error_raised_by_a_middleware_is_rendered_not_masked() -> None:
    class Guard(Middleware):
        @override
        async def on_call_tool(
            self, context: MiddlewareContext[CallToolRequestParams], call_next: CallNext[CallToolRequestParams, ToolResult]
        ) -> ToolResult:
            msg = "request id seen before"
            raise GoneError(msg, hint="send a new one")

    server = await _app().server()
    server.add_middleware(Guard())
    reply = await _call(server, "lookup", {"key": "a"})
    assert reply.is_error
    assert _error(reply)["code"] == "gone"


async def test_an_unknown_tool_names_the_real_tools() -> None:
    reply = await _call(await _app().server(), "nope", {})
    error = _error(reply)
    assert error["code"] == "unknown_tool"
    assert error["details"]["tools"] == ["lookup"]
    assert "lookup" in error["message"] + (error["hint"] or "")


async def test_an_unknown_argument_says_what_the_tool_takes_and_carries_details() -> None:
    reply = await _call(await _app().server(), "lookup", {"key": "a", "nope": 1})
    error = _error(reply)
    assert error["code"] == "unknown_argument"
    assert "it takes key, limit, secret" in error["message"]
    assert error["details"] == {"tool": "lookup", "argument": "nope", "takes": ["key", "limit", "secret"]}


async def test_hint_for_is_consulted_for_an_invalid_argument_too() -> None:
    app = _app(hint_for=lambda tool, arg: f"fix {tool}.{arg}")
    reply = await _call(await app.server(), "lookup", {"key": "a", "limit": "many"})
    error = _error(reply)
    assert error["code"] == "invalid_argument"
    assert error["hint"] == "fix lookup.limit"
    assert error["details"]["argument"] == "limit"


async def test_a_dropped_parameter_is_gone_from_the_schema_and_refused_when_sent() -> None:
    app = _app(shape=lambda t: verbs.drop_params(t, "secret"))
    server = await app.server()
    async with Client(server) as client:
        (tool,) = await client.list_tools()
    assert "secret" not in tool.inputSchema["properties"]
    reply = await _call(server, "lookup", {"key": "a", "secret": "x"})
    assert _error(reply)["code"] == "unknown_argument"
    ok = await _call(server, "lookup", {"key": "a"})
    assert _structured(ok)["secret"] is None


async def test_a_required_parameter_cannot_be_dropped() -> None:
    tool = next(t for t in await _app().tools() if t.name == "lookup")
    with pytest.raises(ValueError, match="key"):
        verbs.drop_params(tool, "key")


async def test_shape_returning_none_drops_the_verb() -> None:
    app = _app(shape=lambda _t: None)
    async with Client(await app.server()) as client:
        assert await client.list_tools() == []


async def test_a_refusal_raised_by_a_function_shape_wrapped_is_a_typed_error_on_the_wire() -> None:
    def shape(tool: Tool) -> Tool | None:
        inner = cast("FunctionTool", tool).fn

        async def refusing(**kwargs: object) -> str:
            msg = "never again"
            raise GoneError(msg)

        refusing.__signature__ = __import__("inspect").signature(inner)  # type: ignore[attr-defined]
        return tool.model_copy(update={"fn": refusing})

    server = await _app(shape=shape).server()
    res = await _call(server, "lookup", {"key": "k"})
    assert res.is_error
    assert _error(res)["code"] == "gone"


async def test_two_verbs_shaped_to_one_name_refuse_to_build() -> None:
    class Two:
        @verbs.read(open_world=False)
        async def a(self) -> int:
            return 1

        @verbs.read(open_world=False)
        async def b(self) -> int:
            return 2

    app = verbs.App("shelf", version="1", shape=lambda tool: tool.model_copy(update={"name": "same"}))
    app.include(Two(), group="two")
    with pytest.raises(verbs.DuplicateToolError, match="'same'"):
        await app.server()


def test_is_read_tells_a_read_from_a_write() -> None:
    class Both:
        @verbs.read(open_world=False)
        async def r(self) -> int:
            return 1

        @verbs.write(destructive=False, idempotent=True, open_world=False)
        async def w(self) -> int:
            return 1

    assert verbs.is_read(Both.r) is True
    assert verbs.is_read(Both.w) is False


async def test_strict_input_validation_reaches_fastmcp_through_the_server_keywords() -> None:
    server = await _app().server(strict_input_validation=True)
    result = await _call(server, "shelf_lookup", {"key": "a", "limit": "7"})
    assert result.is_error
