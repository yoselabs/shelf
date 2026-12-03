"""Regressions found by the review of 0.3.0: each one is a concrete input that gave a wrong answer."""

from __future__ import annotations

from typing import TYPE_CHECKING, override

import pytest
import verbs
from a2effect import AppError
from asgi_token_gate import StaticTokenGate
from fastmcp import Client
from fastmcp.server.middleware import Middleware
from httpx import ASGITransport, AsyncClient

if TYPE_CHECKING:
    from fastmcp.client.client import CallToolResult
    from fastmcp.server.middleware import CallNext, MiddlewareContext
    from fastmcp.tools import ToolResult
    from mcp.types import CallToolRequestParams
    from starlette.types import ASGIApp

H = {"X-Token": "t"}


class LeakError(AppError):
    kind = "bug"
    code = "leak"
    http_status = 500


class RedError(AppError):
    kind = "input"
    code = "red"
    http_status = 400
    cli_exit_code = 3


class Things:
    @verbs.read(open_world=False)
    async def read(self, ref: str = "x") -> dict[str, str]:
        """Read."""
        return {"ref": ref}

    @verbs.read(open_world=False)
    async def number_text(self) -> str:
        """A string that looks like a number."""
        return "123"

    @verbs.read(open_world=False)
    async def word(self) -> str:
        """A plain word."""
        return "v"

    @verbs.read(open_world=False)
    async def leak(self) -> str:
        """A typed bug."""
        msg = "secret internals"
        raise LeakError(msg)

    @verbs.read(open_world=False)
    async def verdict(self) -> verbs.Reply[str]:
        """Exit 0 even though the app maps every value to 3."""
        return verbs.Reply("fine", exit_code=0)

    @verbs.read(open_world=False)
    async def red(self) -> str:
        """Typed refusal that is not an AppError subclass in name only."""
        msg = "no"
        raise RedError(msg)


class Tasks:
    @verbs.read(open_world=False)
    async def read(self, ref: str = "t") -> dict[str, str]:
        """Read."""
        return {"task": ref}


def _auth(inner: ASGIApp) -> ASGIApp:
    return StaticTokenGate(inner, "t", header="X-Token")


def _client(asgi: ASGIApp) -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=asgi), base_url="http://t")


def _text(result: CallToolResult) -> str:
    return str(getattr(result.content[0], "text", ""))


def _app() -> verbs.App:
    app = verbs.App("t", version="1")
    app.include(Things(), group="thing")
    return app


async def test_a_str_reply_is_a_json_string_whatever_it_looks_like() -> None:
    async with _client(await _app().api(auth=_auth)) as http:
        number = await http.get("/v1/number_text", headers=H)
        word = await http.get("/v1/word", headers=H)
    assert number.json() == "123"
    assert word.json() == "v"


async def test_a_typed_bug_is_a_defect_on_the_api_with_no_text_and_a_trace_id() -> None:
    async with _client(await _app().api(auth=_auth)) as http:
        reply = await http.get("/v1/leak", headers=H)
    assert reply.status_code == 500
    assert "trace_id" in reply.json()["details"]


async def test_a_weak_or_listed_if_none_match_gets_a_304() -> None:
    async with _client(await _app().api(auth=_auth, etag=lambda: "r")) as http:
        tag = (await http.get("/v1/read", headers=H)).headers["etag"]
        for header in (f"W/{tag}", f'"other", {tag}', "*"):
            assert (await http.get("/v1/read", headers={**H, "If-None-Match": header})).status_code == 304


async def test_a_reply_exit_code_of_zero_beats_the_apps_exit_for(capsys: pytest.CaptureFixture[str]) -> None:
    cli = await _app().cli(hooks=verbs.CliHooks(exit_for=lambda _n, _v: 3))
    assert await cli.run(["thing", "verdict"], prog="t") == 0
    assert "fine" in capsys.readouterr().out


async def test_a_usage_error_is_returned_not_raised() -> None:
    cli = await _app().cli()
    assert await cli.run(["thing", "read", "--nope"], prog="t") == 2


async def test_two_groups_may_each_have_a_read_through_aliases() -> None:
    class Left:
        @verbs.read(open_world=False)
        async def thing_read(self, ref: str = "x") -> str:
            """Read a thing."""
            return ref

    class Right:
        @verbs.read(open_world=False)
        async def task_read(self, ref: str = "t") -> str:
            """Read a task."""
            return ref

    app = verbs.App("t", version="1")
    app.include(Left(), group="thing")
    app.include(Right(), group="task")
    cli = await app.cli(aliases={"thing_read": ("thing", "read"), "task_read": ("task", "read")})
    parser = cli.parser()
    assert parser.parse_args(["thing", "read", "--ref", "a"]).ref == "a"
    assert parser.parse_args(["task", "read", "--ref", "b"]).ref == "b"


async def test_a_command_named_like_a_verb_is_refused() -> None:
    async def read() -> str:
        return "x"

    app = verbs.App("t", version="1")
    app.include(Things(), group=None)
    with pytest.raises(verbs.DeclarationError):
        await app.cli(commands={"read": read})


async def test_middleware_given_to_server_runs_inside_the_error_middleware() -> None:
    class Gate(Middleware):
        @override
        async def on_call_tool(
            self, context: MiddlewareContext[CallToolRequestParams], call_next: CallNext[CallToolRequestParams, ToolResult]
        ) -> ToolResult:
            msg = "from mw"
            raise RedError(msg)

    server = await _app().server(middleware=[Gate()])
    async with Client(server) as client:
        result = await client.call_tool("read", {}, raise_on_error=False)
    assert result.is_error
    assert "from mw" in _text(result)
    assert result.structured_content is not None


async def test_an_unknown_tool_hint_names_only_the_close_ones() -> None:
    server = await _app().server()
    async with Client(server) as client:
        result = await client.call_tool("rea", {}, raise_on_error=False)
    assert "did you mean: read" in _text(result)
