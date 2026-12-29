from __future__ import annotations

from typing import TYPE_CHECKING

from fastmcp.tools import FunctionTool
from starlette.applications import Starlette
from starlette.responses import Response
from starlette.routing import Mount, Route

from verbs._ops import operations
from verbs._problem import PROBLEM, ElicitationUnavailableError, routing_failure
from verbs._registry import require_declared
from verbs._routes import MAX_QUERY, routes
from verbs._spec import build, dumps

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

    from fastmcp import FastMCP
    from starlette.requests import Request
    from starlette.types import ASGIApp

    from a2effect import AppError

__all__ = ["MAX_QUERY", "PROBLEM", "ElicitationUnavailableError", "document", "mount"]


async def document(server: FastMCP, *, title: str = "API", version: str = "0", prefix: str = "/v1") -> bytes:
    await require_declared(server)
    tools = [t for t in await server.list_tools() if isinstance(t, FunctionTool)]
    return dumps(build(operations(tools), title=title, version=version, prefix=prefix))


async def mount(
    server: FastMCP,
    *,
    etag: Callable[[], str] | None = None,
    errors: Mapping[str, type[AppError]] | None = None,
    title: str = "API",
    version: str = "0",
    prefix: str = "/v1",
    same_origin: Callable[[Request], bool] | None = None,
    fallback: ASGIApp | None = None,
) -> Starlette:
    await require_declared(server)
    tools = [t for t in await server.list_tools() if isinstance(t, FunctionTool)]
    ops = operations(tools)
    body = dumps(build(ops, title=title, version=version, prefix=prefix))

    async def spec(_: object) -> Response:
        return Response(body, media_type="application/json")

    return Starlette(
        routes=[
            Route("/openapi.json", spec),
            *routes(server, ops, etag, errors or {}, prefix=prefix, same_origin=same_origin),
            *([Mount("/", app=fallback)] if fallback is not None else []),
        ],
        exception_handlers={404: routing_failure, 405: routing_failure},
    )
