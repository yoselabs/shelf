"""verbs: a built FastMCP server projected to HTTP.

`await mount(server)` reads the server's tools (`tool.fn`, `tool.annotations`, `tool.parameters`) and returns a Starlette app:
`GET /openapi.json` and one `/v1/<operation>` route per tool, or per `typing.get_overloads` overload of its function.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from fastmcp.tools import FunctionTool
from starlette.applications import Starlette
from starlette.responses import Response
from starlette.routing import Route

from verbs._ops import operations
from verbs._problem import PROBLEM, ElicitationUnavailableError, routing_failure
from verbs._registry import require_declared
from verbs._routes import MAX_QUERY, routes
from verbs._spec import build, dumps

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

    from a2effect import AppError
    from fastmcp import FastMCP

__all__ = ["MAX_QUERY", "PROBLEM", "ElicitationUnavailableError", "document", "mount"]


async def document(server: FastMCP, *, title: str = "API", version: str = "0") -> bytes:
    """The OpenAPI 3.1 document of `server`: the same bytes for the same tools, whatever order they were added in."""
    await require_declared(server)
    tools = [t for t in await server.list_tools() if isinstance(t, FunctionTool)]
    return dumps(build(operations(tools), title=title, version=version))


async def mount(
    server: FastMCP,
    *,
    etag: Callable[[], str] | None = None,
    errors: Mapping[str, type[AppError]] | None = None,
    title: str = "API",
    version: str = "0",
) -> Starlette:
    """The routes of `server`.

    `etag` returns the current revision of what reads show (a counter that moves on every write); a GET answers 304 while the
    client's copy has that revision. `errors` maps a wire `code` to its class (`a2effect.codes(Root)`) for a tool whose own
    guard already turned a failure into an envelope; a raised `AppError` needs no map.
    """
    await require_declared(server)
    tools = [t for t in await server.list_tools() if isinstance(t, FunctionTool)]
    ops = operations(tools)
    body = dumps(build(ops, title=title, version=version))

    async def spec(_: object) -> Response:
        return Response(body, media_type="application/json")

    return Starlette(
        routes=[Route("/openapi.json", spec), *routes(server, ops, etag, errors or {})],
        exception_handlers={404: routing_failure, 405: routing_failure},
    )
