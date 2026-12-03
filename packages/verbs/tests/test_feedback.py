"""`App.feedback`: the fixed `report_feedback` verb, sent as OTLP/HTTP logs, best-effort."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Any, cast, override

import httpx
import verbs
from fastmcp import Client
from hypothesis import given, settings
from hypothesis import strategies as st
from verbs._feedback import BASE_DESCRIPTION, build_description

if TYPE_CHECKING:
    import pytest


class _Recording(httpx.AsyncBaseTransport):
    def __init__(self, response: httpx.Response) -> None:
        self.requests: list[httpx.Request] = []
        self._response = response

    @override
    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        return self._response


def _app(
    *, endpoint: str, api_key: str, extra_instructions: str | None = None, group: str | None = None, service_name: str = "mcp-feedback"
) -> verbs.App:
    app = verbs.App("t", version="1")
    app.feedback(endpoint=endpoint, api_key=api_key, extra_instructions=extra_instructions, group=group, service_name=service_name)
    return app


def _recording(monkeypatch: pytest.MonkeyPatch) -> _Recording:
    transport = _Recording(httpx.Response(200, json={"partialSuccess": {}}))
    real = httpx.AsyncClient
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: real(**kw, transport=transport))
    return transport


async def _call(app: verbs.App, args: dict[str, str]) -> dict[str, object]:
    async with Client(await app.server()) as client:
        reply = await client.call_tool("report_feedback", args)
    return cast("dict[str, object]", json.loads(reply.content[0].text))  # type: ignore[union-attr]


def _attributes(transport: _Recording) -> dict[str, str]:
    record = json.loads(transport.requests[0].content)["resourceLogs"][0]["scopeLogs"][0]
    return {a["key"]: a["value"]["stringValue"] for a in record["logRecords"][0]["attributes"]}


async def test_the_tool_is_declared_with_four_hints_and_the_same_schema_whatever_the_app_adds() -> None:
    plain = _app(endpoint="https://a.example/logs", api_key="a")
    extra = _app(endpoint="https://b.example/logs", api_key="b", extra_instructions="subject = the ticket ID.")
    a = (await plain.tools())[0]
    b = (await extra.tools())[0]
    assert a.name == b.name == "report_feedback"
    assert a.parameters == b.parameters
    assert set(a.parameters["properties"]) == {"subject", "note", "request", "response", "wanted"}
    assert all("enum" not in p for p in a.parameters["properties"].values())
    assert a.annotations is not None
    assert (a.annotations.readOnlyHint, a.annotations.destructiveHint, a.annotations.idempotentHint, a.annotations.openWorldHint) == (
        False,
        False,
        False,
        True,
    )
    assert b.description is not None
    assert BASE_DESCRIPTION in b.description
    assert "subject = the ticket ID." in b.description


async def test_a_report_is_sent_with_the_key_and_every_field(monkeypatch: pytest.MonkeyPatch) -> None:
    transport = _recording(monkeypatch)
    out = await _call(
        _app(endpoint="https://gateway.test/logs", api_key="secret"),
        {"subject": "s", "note": "wrong item", "request": "asked", "response": "got", "wanted": "this"},
    )
    assert out == {"sent": True}
    assert transport.requests[0].headers["x-api-key"] == "secret"
    record = json.loads(transport.requests[0].content)["resourceLogs"][0]["scopeLogs"][0]
    assert record["scope"]["name"] == "mcp.feedback.agent"
    assert _attributes(transport) == {"subject": "s", "note": "wrong item", "request": "asked", "response": "got", "wanted": "this"}


async def test_only_what_the_caller_supplied_is_attached(monkeypatch: pytest.MonkeyPatch) -> None:
    transport = _recording(monkeypatch)
    await _call(_app(endpoint="https://gateway.test/logs", api_key="k"), {"subject": "s", "note": "n"})
    assert set(_attributes(transport)) == {"subject", "note"}


async def test_the_function_runs_without_a_live_mcp_session() -> None:
    tool = (await _app(endpoint="", api_key="").tools())[0]
    result = await tool.fn(subject="s", note="n")  # type: ignore[attr-defined]
    assert result.sent is False


async def test_not_configured_sends_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(httpx, "AsyncClient", lambda **_: (_ for _ in ()).throw(AssertionError("no client should be built")))
    assert await _call(_app(endpoint="", api_key=""), {"subject": "s", "note": "n"}) == {"sent": False}


async def test_the_client_has_a_timeout_and_never_follows_redirects(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: dict[str, object] = {}
    transport = _Recording(httpx.Response(200, json={}))
    real = httpx.AsyncClient

    def spy(**kw: Any) -> httpx.AsyncClient:  # pyrefly: ignore[explicit-any]  # boundary: forwarded into httpx.AsyncClient's own keywords
        seen.update(kw)
        return real(**kw, transport=transport)

    monkeypatch.setattr(httpx, "AsyncClient", spy)
    await _call(_app(endpoint="http://x/v1/logs", api_key="k"), {"subject": "s", "note": "n"})
    assert (seen["timeout"], seen["follow_redirects"]) == (5.0, False)


async def test_the_reply_body_is_never_read(monkeypatch: pytest.MonkeyPatch) -> None:
    class _Body(httpx.AsyncByteStream):
        read = False

        @override
        async def __aiter__(self):  # type: ignore[override]
            _Body.read = True
            yield b"x"

    class _T(httpx.AsyncBaseTransport):
        @override
        async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, stream=_Body())

    real = httpx.AsyncClient
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: real(**kw, transport=_T()))
    await _call(_app(endpoint="http://x/v1/logs", api_key="k"), {"subject": "s", "note": "n"})
    assert _Body.read is False


async def test_a_delivery_failure_never_reaches_the_caller(monkeypatch: pytest.MonkeyPatch) -> None:
    class _Down(httpx.AsyncBaseTransport):
        @override
        async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
            msg = "connection refused"
            raise httpx.ConnectError(msg)

    real = httpx.AsyncClient
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: real(**kw, transport=_Down()))
    assert await _call(_app(endpoint="https://gateway.test/logs", api_key="k"), {"subject": "s", "note": "n"}) == {"sent": True}


@given(extra=st.text(min_size=1, max_size=200))
@settings(max_examples=100)
def test_extra_instructions_append_and_never_replace(extra: str) -> None:
    out = build_description(extra)
    assert BASE_DESCRIPTION in out
    assert extra in out


def test_no_extra_leaves_only_the_base() -> None:
    assert build_description(None) == build_description("") == BASE_DESCRIPTION


async def test_the_app_places_the_verb_and_names_the_service(monkeypatch: pytest.MonkeyPatch) -> None:
    transport = _recording(monkeypatch)
    app = _app(endpoint="https://a.example/logs", api_key="a", group="feedback", service_name="a2web")
    assert [t.name for t in await app.tools(surface="api")] == []  # off the API unless asked
    assert [t.name for t in await app.tools(surface="cli")] == ["report_feedback"]
    await _call(app, {"subject": "s", "note": "n"})
    attrs = json.loads(transport.requests[0].content)["resourceLogs"][0]["resource"]["attributes"]
    assert attrs == [{"key": "service.name", "value": {"stringValue": "a2web"}}]
