"""The MCP surface: every failed call, whatever raised it, is one error result an agent can act on."""

from __future__ import annotations

from typing import TYPE_CHECKING, TypedDict, cast

import verbs
from a2effect.errors import InputError
from fastmcp import Client

if TYPE_CHECKING:
    from collections.abc import Callable

    from fastmcp.client.client import CallToolResult


class NotThereError(InputError):
    kind = "input"
    code = "not_there"
    http_status = 404


class Tools:
    @verbs.read(open_world=False)
    async def refuse(self, name: str) -> str:
        """Always refused."""
        msg = f"no {name}"
        raise NotThereError(msg, hint="try another", details={"name": name})

    @verbs.read(open_world=False)
    async def crash(self) -> str:
        """Always crashes."""
        msg = "secret path /home/x"
        raise RuntimeError(msg)

    @verbs.read(open_world=False)
    async def echo(self, count: int) -> int:
        """Echo."""
        return count


async def _call(app: verbs.App, tool: str, args: dict[str, object]) -> CallToolResult:
    async with Client(await app.server()) as client:
        return await client.call_tool(tool, args, raise_on_error=False)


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


def _app(*, hint_for: Callable[[str, str], str | None] | None = None) -> verbs.App:
    app = verbs.App("demo", version="1", hint_for=hint_for)
    app.include(Tools(), group=None)
    return app


async def test_a_typed_error_leaves_as_its_own_envelope() -> None:
    result = await _call(_app(), "refuse", {"name": "x"})
    assert result.is_error
    error = _error(result)
    assert (error["code"], error["hint"], error["details"]) == ("not_there", "try another", {"name": "x"})
    assert "no x" in _text(result)
    assert "Hint: try another" in _text(result)


async def test_an_untyped_failure_is_a_defect_with_a_trace_id_and_no_original_text() -> None:
    result = await _call(_app(), "crash", {})
    assert result.is_error
    error = _error(result)
    assert error["code"] == "internal_error"
    assert error["details"]["trace_id"]
    assert "secret" not in _text(result)


async def test_an_argument_that_does_not_fit_names_the_argument() -> None:
    result = await _call(_app(), "echo", {"count": "many"})
    error = _error(result)
    assert error["code"] == "invalid_argument"
    assert "count" in error["message"]


async def test_an_unknown_argument_says_the_clients_tool_list_is_stale() -> None:
    result = await _call(_app(), "echo", {"count": 1, "gone": 2})
    error = _error(result)
    assert error["code"] == "unknown_argument"
    assert "gone" in error["message"]
    assert "reconnect" in error["hint"]


async def test_the_app_can_say_what_to_use_instead_of_a_removed_argument() -> None:
    seen: list[tuple[str, str]] = []

    def hint_for(tool: str, argument: str) -> str | None:
        seen.append((tool, argument))
        return "use `count`, not `gone`"

    result = await _call(_app(hint_for=hint_for), "echo", {"count": 1, "gone": 2})
    assert _error(result)["hint"] == "use `count`, not `gone`"
    assert seen == [("echo", "gone")]


async def test_a_call_that_works_is_untouched() -> None:
    result = await _call(_app(), "echo", {"count": 3})
    assert not result.is_error
    assert _text(result) == "3"
