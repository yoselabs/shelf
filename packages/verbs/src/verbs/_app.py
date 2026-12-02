"""The app: one FastMCP registry, and each surface a view of it."""

from __future__ import annotations

import inspect
from typing import TYPE_CHECKING, Any

from a2effect import UnexpectedDefect

from verbs._declare import TAG, Surface
from verbs._registry import require_declared, require_grouped

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

    from a2effect import AppError
    from fastmcp import FastMCP
    from fastmcp.tools import Tool
    from starlette.applications import Starlette
    from starlette.types import ASGIApp

    from verbs._cli import Cli

STAMP = "__fastmcp__"


def _on(tool: Tool, surface: Surface) -> bool:
    """A tool is on a surface when it carries that tag, or carries no surface tag at all (a raw tool)."""
    surfaces = {t for t in tool.tags if t.startswith(TAG)}
    return not surfaces or f"{TAG}{surface}" in surfaces


class App:
    """`registry` is the only list of verbs; `server()`, `tools()` and the other surfaces are read from it each call."""

    def __init__(
        self,
        name: str,
        *,
        version: str,
        instructions: str | None = None,
        hint_for: Callable[[str, str], str | None] | None = None,
        shape: Callable[[Tool], Tool] | None = None,
    ) -> None:
        from fastmcp import FastMCP  # noqa: PLC0415 - `import verbs` must not import fastmcp

        self.name = name
        self.version = version
        self.instructions = instructions
        self.hint_for = hint_for
        self.shape = shape
        self.registry: FastMCP = FastMCP(name, version=version, instructions=instructions)

    def add(self, verb: Callable[..., Any], *, group: str | None) -> None:  # Any: a verb's parameters and result are of any type
        """Register a function or bound method declared with `verbs.read` or `verbs.write`; `group=None` says it is flat, on purpose."""
        from fastmcp.tools import FunctionTool  # noqa: PLC0415

        if not hasattr(verb, STAMP):
            msg = f"{getattr(verb, '__qualname__', verb)!r} was not declared: decorate it with verbs.read or verbs.write"
            raise TypeError(msg)
        tool = FunctionTool.from_function(verb)
        if group is not None:
            tool = tool.model_copy(update={"tags": {*tool.tags, f"group:{group}"}})
        self.registry.add_tool(tool)

    def include(self, owner: object, *, group: str | None) -> None:
        """Register every declared method of `owner`, bound to it."""
        for attr in dir(type(owner)):
            if hasattr(inspect.getattr_static(type(owner), attr), STAMP):
                self.add(getattr(owner, attr), group=group)

    async def tools(self, *, surface: Surface | None = None) -> list[Tool]:
        """The registry's tools, checked; those on `surface` when given."""
        await require_declared(self.registry)
        every = await self.registry.list_tools()
        require_grouped(every)
        return [t for t in every if surface is None or _on(t, surface)]

    async def server(self) -> FastMCP:
        """A FastMCP server of the verbs on the MCP surface. Add middleware to it; check it again with `verbs.require_declared` at serve."""
        from fastmcp import FastMCP  # noqa: PLC0415
        from fastmcp.tools import FunctionTool  # noqa: PLC0415

        from verbs._arg_errors import ArgumentErrorMiddleware  # noqa: PLC0415
        from verbs._problem import render_fault  # noqa: PLC0415
        from verbs._schema import lean  # noqa: PLC0415
        from verbs._wire import ErrorWire  # noqa: PLC0415

        wire = ErrorWire(UnexpectedDefect)
        server = FastMCP(self.name, version=self.version, instructions=self.instructions)
        for tool in await self.tools(surface="mcp"):
            if isinstance(tool, FunctionTool):
                tool = tool.model_copy(update={"fn": wire.guard(tool.fn), "parameters": lean(tool.parameters), "output_schema": None})  # noqa: PLW2901
            if self.shape is not None:
                tool = self.shape(tool)  # noqa: PLW2901
            server.add_tool(tool)
        server.add_middleware(ArgumentErrorMiddleware(lambda fault: wire.result(render_fault(fault, self.hint_for))))
        await require_declared(server)
        return server

    async def cli(self) -> Cli:
        """The argparse tree of the verbs on the CLI surface, checked: `<group> <verb> --flags`."""
        from fastmcp.tools import FunctionTool  # noqa: PLC0415

        from verbs._cli import Cli  # noqa: PLC0415

        verbs: dict[str, tuple[str | None, Callable[..., Any]]] = {}  # Any: a verb takes and returns any type
        for tool in await self.tools(surface="cli"):
            if isinstance(tool, FunctionTool):
                group = next((t.removeprefix("group:") for t in tool.tags if t.startswith("group:")), None)
                verbs[tool.name] = (group, tool.fn)
        return Cli(verbs)

    async def api(
        self,
        *,
        auth: Callable[[ASGIApp], ASGIApp],
        etag: Callable[[], str] | None = None,
        errors: Mapping[str, type[AppError]] | None = None,
    ) -> ASGIApp:
        """The checked HTTP routes of the API-surface verbs, wrapped by `auth` (no default: an ungated API is not offered)."""
        from fastmcp import FastMCP  # noqa: PLC0415

        from verbs._api import mount  # noqa: PLC0415

        server = FastMCP(self.name, version=self.version, instructions=self.instructions)
        for tool in await self.tools(surface="api"):
            # No output schema: FastMCP would wrap a list or scalar reply as {"result": ...}; the API replies with the value itself.
            server.add_tool(tool.model_copy(update={"output_schema": None}))
        routes: Starlette = await mount(server, etag=etag, errors=errors, title=self.name, version=self.version)
        return auth(routes)

    def feedback(self, *, endpoint: str, api_key: str, extra_instructions: str | None = None) -> None:
        """Add the fixed `report_feedback` verb: OTLP/HTTP logs to `endpoint`, best-effort; `extra_instructions` extends its description."""
        from verbs._feedback import register  # noqa: PLC0415

        register(self, endpoint=endpoint, api_key=api_key, extra_instructions=extra_instructions)
