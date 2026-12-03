"""A built FastMCP server in, OpenAPI 3.1 and Starlette routes out."""

from __future__ import annotations

import json
from pathlib import Path
from typing import TYPE_CHECKING, Literal, overload, override

import httpx
import pytest
import verbs
from a2effect.errors import PolicyError
from asgi_token_gate import StaticTokenGate
from fastmcp import Context, FastMCP
from fastmcp.exceptions import ToolError
from fastmcp.server.middleware import CallNext, Middleware, MiddlewareContext
from fastmcp.tools import ToolResult
from mcp.shared.exceptions import McpError
from mcp.types import ErrorData
from pydantic import BaseModel
from starlette.routing import Route
from verbs import MAX_QUERY

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

    from a2effect import AppError
    from mcp.types import CallToolRequestParams
    from starlette.applications import Starlette
    from starlette.types import ASGIApp

CHANGES = {"readOnlyHint": False, "destructiveHint": False, "idempotentHint": False, "openWorldHint": False}


class Note(BaseModel):
    id: str
    text: str


class NoteBatch(BaseModel):
    notes: list[Note]


class LockedError(PolicyError):
    kind = "policy"
    code = "locked"
    http_status = 423


class Calls:
    def __init__(self) -> None:
        self.names: list[str] = []


@pytest.fixture
def calls() -> Calls:
    return Calls()


@pytest.fixture
def server(calls: Calls) -> FastMCP:
    app = FastMCP("demo")
    read_only = {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False}
    changes = {"readOnlyHint": False, "destructiveHint": False, "idempotentHint": False, "openWorldHint": False}

    @overload
    def read(*, ref: str) -> Note: ...
    @overload
    def read(*, refs: list[str]) -> NoteBatch: ...
    def read(*, ref: str | None = None, refs: list[str] | None = None) -> Note | NoteBatch:
        """Read one note, or many."""
        calls.names.append("read")
        return Note(id=ref, text="x") if ref is not None else NoteBatch(notes=[Note(id=i, text="x") for i in refs or []])

    def find(text: str, limit: int = 10, kind: Literal["a", "b"] | None = None, exact: bool = False) -> NoteBatch:
        """Find notes."""
        calls.names.append("find")
        return NoteBatch(notes=[Note(id=str(limit), text=text)])

    def query(where: dict[str, object]) -> NoteBatch:  # a JSON filter
        """A read whose input is an object."""
        return NoteBatch(notes=[])

    def write(note: str, text: str) -> Note:
        """Write a note."""
        calls.names.append("write")
        return Note(id=note, text=text)

    def locked() -> Note:
        """Always refused."""
        msg = "the vault is locked"
        raise LockedError(msg)

    def boom() -> Note:
        """Always a bug."""
        msg = "secret detail"
        raise KeyError(msg)

    async def ask(ctx: Context) -> Note:
        """Asks the user."""
        await ctx.elicit("sure?", response_type=str)
        return Note(id="a", text="a")

    for fn in (read, find, query, write, locked, boom, ask):
        app.tool(fn, output_schema=None, annotations=read_only if fn in (read, find, query) else changes)
    return app


def errors() -> dict[str, type[AppError]]:
    return {"locked": LockedError}


GOLDEN = Path(__file__).parent / "golden" / "openapi.json"
BASE = "http://app.test"


async def _client(app: ASGIApp) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=BASE)


@pytest.fixture
async def app(server: FastMCP) -> Starlette:
    return await verbs.mount(server, etag=lambda: "r1", errors=errors())


@pytest.fixture
async def http(app: ASGIApp) -> AsyncIterator[httpx.AsyncClient]:
    async with await _client(app) as client:
        yield client


async def test_the_document_is_the_golden_snapshot(server: FastMCP) -> None:
    assert await verbs.document(server, title="demo", version="1") == GOLDEN.read_bytes()


async def test_the_document_is_the_same_bytes_whatever_order_the_tools_were_added_in(server: FastMCP, calls: Calls) -> None:
    first = await verbs.document(server)
    backwards = FastMCP("demo")
    for tool in reversed(await server.list_tools()):
        backwards.add_tool(tool)
    assert await verbs.document(backwards) == first


async def test_each_operation_has_the_verb_its_input_allows(server: FastMCP) -> None:
    paths = json.loads(await verbs.document(server))["paths"]
    methods = {path: sorted(item) for path, item in paths.items()}
    assert methods == {
        "/v1/ask": ["post"],
        "/v1/boom": ["post"],
        "/v1/find": ["get", "post"],  # flat scalars: a GET, and a POST for an input too big for a URL
        "/v1/locked": ["post"],
        "/v1/query": ["post"],  # read-only, but an object parameter: POST
        "/v1/read": ["get", "post"],
        "/v1/read_2": ["post"],  # an array parameter
        "/v1/write": ["post"],
    }


async def test_an_overload_is_an_operation_with_its_own_input_and_reply(server: FastMCP) -> None:
    spec = json.loads(await verbs.document(server))
    schemas = spec["components"]["schemas"]
    assert schemas["read_args"]["required"] == ["ref"]
    assert schemas["read_2_args"]["required"] == ["refs"]
    assert "refs" not in schemas["read_args"]["properties"]
    replies = {
        op: spec["paths"][f"/v1/{op}"]["post"]["responses"]["200"]["content"]["application/json"]["schema"] for op in ("read", "read_2")
    }
    assert replies == {"read": {"$ref": "#/components/schemas/Note"}, "read_2": {"$ref": "#/components/schemas/NoteBatch"}}


async def test_a_flat_read_is_a_get_with_an_etag_and_a_304(http: httpx.AsyncClient, calls: Calls) -> None:
    first = await http.get("/v1/find", params={"text": "hi", "limit": "3", "exact": "true"})
    assert first.status_code == 200
    assert first.json() == {"notes": [{"id": "3", "text": "hi"}]}
    assert first.headers["cache-control"] == "private, no-cache"
    tag = first.headers["etag"]
    again = await http.get("/v1/find", params={"text": "hi", "limit": "3", "exact": "true"}, headers={"If-None-Match": tag})
    assert again.status_code == 304
    assert again.headers["etag"] == tag
    assert again.headers["cache-control"] == "private, no-cache"
    assert calls.names == ["find"]  # the 304 ran no tool


async def test_the_etag_ignores_argument_order_and_follows_the_revision(server: FastMCP) -> None:
    revision = ["r1"]
    app = await verbs.mount(server, etag=lambda: revision[0])
    async with await _client(app) as http:
        a = (await http.get("/v1/find?text=hi&limit=2")).headers["etag"]
        b = (await http.get("/v1/find?limit=2&text=hi")).headers["etag"]
        other = (await http.get("/v1/find?text=hi&limit=3")).headers["etag"]
        revision[0] = "r2"
        moved = await http.get("/v1/find?text=hi&limit=2", headers={"If-None-Match": a})
    assert a == b
    assert other != a
    assert moved.status_code == 200
    assert moved.headers["etag"] != a


@pytest.mark.parametrize("path", ["/v1/query", "/v1/read_2", "/v1/write", "/v1/locked"])
async def test_an_operation_that_is_not_a_flat_read_refuses_get(http: httpx.AsyncClient, path: str) -> None:
    reply = await http.get(path)
    assert (reply.status_code, reply.headers["content-type"]) == (405, "application/problem+json")


async def test_a_write_and_a_big_read_are_json_posts(http: httpx.AsyncClient) -> None:
    written = await http.post("/v1/write", json={"note": "n", "text": "t"})
    assert written.json() == {"id": "n", "text": "t"}
    assert "etag" not in written.headers
    text = "x" * (MAX_QUERY + 1)
    assert (await http.get("/v1/find", params={"text": text})).status_code == 414
    big = await http.post("/v1/find", json={"text": text})
    assert big.status_code == 200
    batch = await http.post("/v1/read_2", json={"refs": ["a", "b"]})
    assert [n["id"] for n in batch.json()["notes"]] == ["a", "b"]


@pytest.mark.parametrize(
    ("request_", "status", "code"),
    [
        (("GET", "/v1/find", {}), 400, "invalid_argument"),
        (("GET", "/v1/find?text=a&text=b", {}), 400, "invalid_argument"),
        (("GET", "/v1/find?text=a&limit=many", {}), 400, "invalid_argument"),
        (("POST", "/v1/write", {"note": "x"}), 400, "invalid_argument"),
        (("POST", "/v1/locked", {}), 423, "locked"),
        (("POST", "/v1/boom", {}), 500, "internal_error"),
        (("POST", "/v1/ask", {}), 501, "elicitation_unavailable"),
        (("POST", "/v1/nope", {}), 404, None),
    ],
)
async def test_a_failure_is_problem_json_with_the_status_of_its_class(
    http: httpx.AsyncClient, request_: tuple[str, str, dict[str, object]], status: int, code: str | None
) -> None:
    method, path, body = request_
    reply = await http.request(method, path, json=body or None)
    assert reply.status_code == status
    if code is not None:
        assert reply.headers["content-type"] == "application/problem+json"
        assert reply.json()["code"] == code
    assert "secret detail" not in reply.text


async def test_an_mcp_error_from_elicit_is_the_same_unavailable_error() -> None:
    server = FastMCP("demo")

    async def ask() -> str:
        raise McpError(ErrorData(code=-32601, message="Elicitation not supported"))

    server.tool(ask, output_schema=None, annotations=CHANGES)
    async with await _client(await verbs.mount(server)) as http:
        reply = await http.post("/v1/ask", json={})
    assert (reply.status_code, reply.json()["code"]) == (501, "elicitation_unavailable")


class _Guard(Middleware):
    """An app's guard: a failure becomes an error result carrying the wire envelope."""

    @override
    async def on_call_tool(
        self, context: MiddlewareContext[CallToolRequestParams], call_next: CallNext[CallToolRequestParams, ToolResult]
    ) -> ToolResult:
        try:
            return await call_next(context)
        except ToolError as exc:
            envelope = LockedError(str(exc.__cause__)).to_envelope_dict()
            return ToolResult(structured_content={"error": envelope}, is_error=True)


async def test_a_guard_that_returns_the_envelope_is_given_the_status_of_its_code(server: FastMCP) -> None:
    server.add_middleware(_Guard())
    async with await _client(await verbs.mount(server)) as http:
        unknown = await http.post("/v1/locked", json={})
        known = await (await _client(await verbs.mount(server, errors=errors()))).post("/v1/locked", json={})
    assert (unknown.status_code, known.status_code) == (500, 423)
    assert known.json()["code"] == "locked"


async def test_a_write_from_another_origin_is_refused_and_a_same_origin_one_is_not(http: httpx.AsyncClient, calls: Calls) -> None:
    hostile = await http.post("/v1/write", json={"note": "n", "text": "t"}, headers={"Origin": "http://evil.test"})
    assert (hostile.status_code, hostile.json()["code"]) == (403, "cross_origin")
    assert calls.names == []
    assert (await http.post("/v1/write", json={"note": "n", "text": "t"}, headers={"Origin": BASE})).status_code == 200


async def test_every_route_answers_401_behind_the_token_gate(app: Starlette) -> None:
    gated = StaticTokenGate(app, "secret", header="X-Token")
    routes = [r for r in app.routes if isinstance(r, Route)]
    assert len(routes) == 9
    async with await _client(gated) as http:
        for route in routes:
            for method in route.methods or ():
                assert (await http.request(method, route.path)).status_code == 401, (method, route.path)
        assert (await http.get("/openapi.json", headers={"X-Token": "secret"})).status_code == 200


class A(BaseModel):
    x: int


def _one() -> A:
    return A(x=1)


def _two() -> A:
    return A(x=1)


Other = type("A", (BaseModel,), {"__annotations__": {"y": str}, "__module__": __name__})


def _three() -> object:
    return Other(y="")


_three.__annotations__["return"] = Other  # a second model named A


async def test_two_tools_that_name_one_schema_differently_are_refused() -> None:
    server = FastMCP("demo")
    server.tool(_one, output_schema=None, annotations=CHANGES)
    server.tool(_two, output_schema=None, annotations=CHANGES)
    assert b'"A"' in await verbs.document(server)  # the same schema twice is one component
    server.tool(_three, output_schema=None, annotations=CHANGES)
    with pytest.raises(ValueError, match="two different schemas"):
        await verbs.document(server)


async def test_a_tool_without_a_return_annotation_is_refused() -> None:
    server = FastMCP("demo")

    def loose():
        return 1

    server.tool(loose, annotations=CHANGES)
    with pytest.raises(TypeError, match="return annotation"):
        await verbs.document(server)
