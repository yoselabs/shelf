"""The Starlette routes: GET with ETag and 304, POST with a JSON body, every failure `problem+json`."""

from __future__ import annotations

import json
import typing
from collections import abc
from typing import TYPE_CHECKING, Any
from urllib.parse import urlsplit

from content_digest import digest_text
from fastmcp.tools import ToolResult
from mcp.types import TextContent
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from mcp_http._problem import CrossOriginError, InvalidArgumentError, QueryTooLongError, classify, from_envelope, problem

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable, Mapping

    from a2effect import AppError
    from fastmcp import FastMCP
    from starlette.requests import Request

    from mcp_http._ops import Operation

MAX_QUERY = 2048
CACHE_CONTROL = "private, no-cache"


def routes(server: FastMCP, ops: list[Operation], etag: Callable[[], str] | None, errors: Mapping[str, type[AppError]]) -> list[Route]:
    return [Route(f"/v1/{op.id}", _handler(server, op, etag, errors), methods=["GET", "POST"] if op.get else ["POST"]) for op in ops]


def _handler(
    server: FastMCP, op: Operation, etag: Callable[[], str] | None, errors: Mapping[str, type[AppError]]
) -> Callable[[Request], Awaitable[Response]]:
    async def handle(request: Request) -> Response:
        headers: dict[str, str] = {}
        if request.method == "GET":
            tag = _etag(etag(), request) if etag is not None else None
            headers = {"Cache-Control": CACHE_CONTROL} | ({"ETag": tag} if tag is not None else {})
            if tag is not None and request.headers.get("if-none-match") == tag:
                return Response(status_code=304, headers=headers)
            arguments = _query(request)
        else:
            if not _same_origin(request):
                return problem(CrossOriginError("a write from another origin is refused"))
            arguments = await _body(request)
        if isinstance(arguments, Response):
            return arguments
        reply = await _call(server, op, arguments, errors)
        if reply.status_code == 200:
            reply.headers.update(headers)
        return reply

    return handle


async def _call(server: FastMCP, op: Operation, arguments: dict[str, Any], errors: Mapping[str, type[AppError]]) -> Response:  # Any: JSON
    try:
        result = await server.call_tool(op.tool, arguments)
    except Exception as exc:  # noqa: BLE001 - every failure of a tool call becomes a typed problem
        return problem(classify(exc))
    if not isinstance(result, ToolResult):
        return problem(InvalidArgumentError("the tool started a task; HTTP has no task protocol"))
    payload = result.structured_content
    if payload is None:
        text = [c.text for c in result.content if isinstance(c, TextContent)]
        payload = _json(text[0]) if len(text) == 1 else _empty(op) if not text else {"text": text}
    if getattr(result, "is_error", False) and isinstance(payload, dict):
        envelope = payload.get("error", payload)
        return from_envelope(envelope if isinstance(envelope, dict) else payload, errors)
    return JSONResponse(payload)


def _query(request: Request) -> dict[str, str] | Response:
    if len(request.url.query) > MAX_QUERY:
        return problem(QueryTooLongError(f"a query over {MAX_QUERY} characters is refused; POST the same arguments as JSON"))
    items = request.query_params.multi_items()
    if len({k for k, _ in items}) != len(items):
        return problem(InvalidArgumentError("a query parameter is given twice"))
    return dict(items)


async def _body(request: Request) -> dict[str, Any] | Response:  # Any: JSON
    try:
        arguments = json.loads(await request.body() or b"{}")
    except ValueError:
        arguments = None
    if not isinstance(arguments, dict):
        return problem(InvalidArgumentError("the body must be a JSON object of the arguments"))
    return arguments


def _same_origin(request: Request) -> bool:
    """A browser sends `Origin` on a cross-site write; its host must be this one. No `Origin` is not a browser."""
    origin = request.headers.get("origin")
    return origin is None or urlsplit(origin).netloc == request.headers.get("host")


def _etag(revision: str, request: Request) -> str:
    """The revision and the request, arguments in name order: the same query written another way is the same entity."""
    key = request.url.path + "?" + "&".join(f"{k}={v}" for k, v in sorted(request.query_params.multi_items()))
    return f'"{digest_text(f"{revision}|{key}", length=32)}"'


def _empty(op: Operation) -> list[Any] | None:  # Any: whatever the tool listed
    """A tool that said nothing: an empty list when it lists, else null (never `{"text": []}`)."""
    return [] if typing.get_origin(op.returns) in (list, abc.Sequence) or op.returns is list else None


def _json(text: str) -> Any:  # Any: whatever the tool said
    try:
        return json.loads(text)
    except ValueError:
        return {"text": [text]}
