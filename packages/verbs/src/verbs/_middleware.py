"""The middleware every verbs server carries: typed errors rendered, unknown tools named, argument faults explained."""

from __future__ import annotations

import difflib
from typing import TYPE_CHECKING, override

from fastmcp.exceptions import NotFoundError
from fastmcp.server.middleware import Middleware

from verbs._problem import UnknownToolError
from verbs._wire import TypedError

if TYPE_CHECKING:
    import mcp.types as mt
    from fastmcp.server.middleware import CallNext, MiddlewareContext
    from fastmcp.tools import ToolResult

    from verbs._wire import ErrorWire


class ErrorMiddleware(Middleware):
    """Render a typed error that a middleware (or FastMCP) raised before the tool ran, through the app's wire.

    FastMCP masks an exception that leaves a middleware as a generic failure; a typed error is the app's own words, so it
    leaves as :meth:`~verbs._wire.ErrorWire.result`. An untyped one passes through untouched.
    """

    def __init__(self, wire: ErrorWire) -> None:
        self._wire = wire

    @override
    async def on_call_tool(
        self, context: MiddlewareContext[mt.CallToolRequestParams], call_next: CallNext[mt.CallToolRequestParams, ToolResult]
    ) -> ToolResult:
        try:
            return await call_next(context)
        except Exception as exc:
            if isinstance(exc, TypedError):
                return self._wire.result(exc)
            raise


class UnknownToolMiddleware(Middleware):
    """A call to a tool the server does not have is `unknown_tool`, with the names of the tools it has."""

    def __init__(self, wire: ErrorWire) -> None:
        self._wire = wire

    @override
    async def on_call_tool(
        self, context: MiddlewareContext[mt.CallToolRequestParams], call_next: CallNext[mt.CallToolRequestParams, ToolResult]
    ) -> ToolResult:
        try:
            return await call_next(context)
        except NotFoundError:
            server = context.fastmcp_context.fastmcp  # type: ignore[union-attr]
            names = sorted(t.name for t in await server.list_tools())
            asked = context.message.name
            near = difflib.get_close_matches(asked, names, n=5, cutoff=0.4) or names[:5]
            error = UnknownToolError(
                f"no tool {asked!r}", hint=f"did you mean: {', '.join(near)}" if near else None, details={"tool": asked, "tools": names}
            )
            return self._wire.result(error)
