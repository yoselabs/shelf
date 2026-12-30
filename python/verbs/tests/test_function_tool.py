from __future__ import annotations

import functools
import gc
import inspect
import weakref
from typing import TYPE_CHECKING, Annotated
from unittest.mock import patch

import pytest
from fastmcp import Client, Context
from fastmcp.tools import FunctionTool
from mcp.types import TextContent, ToolAnnotations
from pydantic import Field

import verbs

if TYPE_CHECKING:
    from collections.abc import Callable

    from fastmcp.tools import Tool


class Counter:
    def __init__(self, value: str) -> None:
        self.value = value

    @verbs.read(open_world=False, description="Read a value")
    async def value_of(self, key: Annotated[str, Field(description="The key")] = "x") -> str:
        return f"{self.value}:{key}"


def _tracked_schema(fn: Callable[..., object]) -> Callable[..., object]:
    @functools.wraps(fn)
    async def wrapped(*args: object, **kwargs: object) -> object:
        result = fn(*args, **kwargs)
        return await result if inspect.isawaitable(result) else result

    return wrapped


def _counter_app(value: str, shape: Callable[[Tool], Tool | None] | None = None) -> verbs.App:
    app = verbs.App("counter", version="1", shape=shape)
    app.include(Counter(value), group=None)
    return app


@pytest.mark.parametrize("surface", ["sync", "async", "api"])
@pytest.mark.parametrize("foreign_tools", [0, 4])
async def test_schema_is_built_once_and_each_tool_calls_its_owner(surface: str, foreign_tools: int) -> None:
    class Owner:
        def __init__(self, value: str) -> None:
            self.value = value

        @verbs.read(open_world=False)
        @_tracked_schema
        async def own(self, key: str = "x") -> str:
            return f"{self.value}:{key}"

    with patch.object(FunctionTool, "from_function", wraps=FunctionTool.from_function) as build:
        for _ in range(foreign_tools):
            FunctionTool.from_function(Counter("unrelated").value_of)
        servers = []
        for value in ("first", "second"):
            app = verbs.App("owners", version="1")
            app.include(Owner(value), group=None)
            servers.append(app.build_server() if surface == "sync" else await app.api_server() if surface == "api" else await app.server())
        assert (
            sum(getattr(call.args[0] if call.args else call.kwargs.get("fn"), "__name__", None) == "own" for call in build.call_args_list)
            == 1
        )
    for server, value in zip(servers, ("first", "second"), strict=True):
        async with Client(server) as client:
            result = await client.call_tool("own", {"key": "k"})
            assert isinstance(result.content[0], TextContent)
            assert result.content[0].text == f"{value}:k"


def test_cached_schema_matches_a_fresh_fastmcp_tool() -> None:
    owner = Counter("first")
    app = _counter_app("second")
    first = app.build_tools()[0]
    second = _counter_app("third").build_tools()[0]
    fresh = FunctionTool.from_function(
        owner.value_of,
        description="Read a value",
        tags={"surface:mcp", "surface:cli", "surface:api"},
        annotations=ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False),
    )
    assert first.model_dump(exclude={"fn"}) == second.model_dump(exclude={"fn"}) == fresh.model_dump(exclude={"fn"})


async def test_a_shape_hook_cannot_mutate_the_next_apps_schema_or_annotations() -> None:
    expected = _counter_app("first").build_tools()[0].model_dump(exclude={"fn"})

    def mutate(tool: Tool) -> Tool:
        tool.parameters["properties"]["key"]["description"] = "changed"
        tool.parameters["required"] = ["key"]
        tool.tags.add("changed")
        assert tool.annotations is not None
        tool.annotations.title = "changed"
        return tool

    await _counter_app("second", mutate).server()
    assert _counter_app("third").build_tools()[0].model_dump(exclude={"fn"}) == expected


def test_changing_the_declaration_changes_the_tool() -> None:
    @verbs.read(open_world=False, name="first", title="First", description="Before")
    def word(value: str = "old") -> str:
        return value

    app = verbs.App("word", version="1")
    app.add(word, group="one")
    before = app.build_tools()[0]
    verbs.write(destructive=True, idempotent=False, open_world=True, name="second", title="Second", description="After")(word)
    other = verbs.App("word", version="1")
    other.add(word, group="two")
    after = other.build_tools()[0]
    assert (before.name, before.title, before.description) == ("first", "First", "Before")
    assert (after.name, after.title, after.description) == ("second", "Second", "After")
    assert before.annotations != after.annotations
    assert before.tags != after.tags


@pytest.mark.parametrize("change", ["annotation", "default", "name", "field", "signature"])
def test_changing_function_metadata_rebuilds_the_tool(change: str) -> None:
    @verbs.read(open_world=False)
    def word(value: str = "old") -> str:
        return value

    app = verbs.App("word", version="1")
    app.add(word, group=None)
    before = app.build_tools()[0]
    match change:
        case "annotation":
            word.__annotations__["value"] = int
        case "default":
            word.__defaults__ = ("new",)
        case "name":
            word.__name__ = "new"
        case "field":
            word.__annotations__["value"] = Annotated[str, Field(description="New field")]
        case "signature":
            word.__dict__["__signature__"] = inspect.signature(word).replace(return_annotation=int)
        case _:
            pytest.fail(change)
    after = app.build_tools()[0]
    assert before.model_dump(exclude={"fn"}) != after.model_dump(exclude={"fn"})


async def test_context_injection_keeps_the_current_server() -> None:
    class Owner:
        @verbs.read(open_world=False)
        async def server_name(self, ctx: Context) -> str:
            return ctx.fastmcp.name

    for name in ("first", "second"):
        app = verbs.App(name, version="1")
        app.include(Owner(), group=None)
        async with Client(app.build_server()) as client:
            result = await client.call_tool("server_name", {})
            assert isinstance(result.content[0], TextContent)
            assert result.content[0].text == name


def test_cached_schemas_do_not_keep_the_original_function_or_owner_alive() -> None:
    class Owner:
        @verbs.read(open_world=False)
        @_tracked_schema
        def own(self, key: str) -> str:
            return key

    owner = Owner()
    function_ref = weakref.ref(Owner.own)
    owner_ref = weakref.ref(owner)
    app = verbs.App("weak", version="1")
    app.include(owner, group=None)
    with patch.object(FunctionTool, "from_function", wraps=FunctionTool.from_function) as build:
        app.build_tools()
        app.build_tools()
        assert build.call_count == 1
    del app, owner, Owner
    gc.collect()
    assert function_ref() is None
    assert owner_ref() is None


async def test_dropping_parameters_does_not_rebuild_or_change_the_next_app() -> None:
    class Owner:
        def __init__(self, value: str) -> None:
            self.value = value

        @verbs.read(open_world=False)
        async def own(self, key: str = "default") -> str:
            return f"{self.value}:{key}"

    def drop(tool: Tool) -> Tool:
        return verbs.drop_params(tool, "key")

    with patch.object(FunctionTool, "from_function", wraps=FunctionTool.from_function) as build:
        first = verbs.App("first", version="1", shape=drop)
        first.include(Owner("first"), group=None)
        server = first.build_server()
        second = verbs.App("second", version="1")
        second.include(Owner("second"), group=None)
        full = second.build_tools()[0]
        assert build.call_count == 1
    assert "key" in full.parameters["properties"]
    async with Client(server) as client:
        result = await client.call_tool("own", {})
        assert isinstance(result.content[0], TextContent)
        assert result.content[0].text == "first:default"


async def test_class_inclusions_reuse_the_schema_and_still_refuse_execution() -> None:
    class Owner:
        @verbs.read(open_world=False)
        async def own(self, key: str) -> str:
            return key

    tools = []
    with patch.object(FunctionTool, "from_function", wraps=FunctionTool.from_function) as build:
        for _ in range(2):
            app = verbs.App("unbound", version="1")
            app.include(Owner, group=None)
            tools.extend(app.build_tools())
        assert build.call_count == 1
    for tool in tools:
        assert isinstance(tool, FunctionTool)
        with pytest.raises(verbs.UnboundVerbError, match="included as a class"):
            await tool.fn(key="value")


def test_class_inclusion_wrappers_do_not_keep_the_member_alive() -> None:
    class Owner:
        @verbs.read(open_world=False)
        async def own(self) -> str:
            return "value"

    reference = weakref.ref(Owner.own)
    app = verbs.App("unbound", version="1")
    app.include(Owner, group=None)
    app.build_tools()
    bound = verbs.App("bound", version="1")
    bound.include(Owner(), group=None)
    bound.build_tools()
    del app, bound, Owner
    gc.collect()
    assert reference() is None


def test_a_rewrapped_member_of_an_included_class_keeps_its_own_behaviour() -> None:
    class Base:
        @verbs.read(open_world=False)
        def own(self, key: str) -> str:
            return key

    verbs.App("base", version="1").include(Base, group=None)

    @functools.wraps(Base.__dict__["own"])
    def rewrapped(self: object, key: str, extra: str = "x") -> str:
        return key + extra

    rewrapped.__dict__["__signature__"] = inspect.signature(rewrapped, follow_wrapped=False)

    class Other:
        own = rewrapped

    app = verbs.App("other", version="1")
    app.include(Other, group=None)
    assert "extra" in app.build_tools()[0].parameters["properties"]
