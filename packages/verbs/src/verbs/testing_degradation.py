"""Test helper: one call of a verb on each surface, to prove a missing feature fails that call, never the mount."""

from __future__ import annotations

import json
from dataclasses import dataclass
from enum import StrEnum
from typing import TYPE_CHECKING

from fastmcp import Client

import verbs
from verbs._problem import classify

if TYPE_CHECKING:
    from fastmcp import FastMCP
    from fastmcp.client.transports import FastMCPTransport

    from verbs._jsondoc import JsonObject

__all__ = ["Outcome", "Surface"]


@dataclass(frozen=True, slots=True)
class Outcome:
    ok: bool
    code: str | None  # the wire `code` of a typed failure (HTTP only; an MCP error result carries text)


async def _accept(*_: object) -> dict[str, str]:  # fastmcp's handler signature
    return {"value": "yes"}


class Surface(StrEnum):
    MCP_ELICITING = "mcp client with elicitation"
    MCP_PLAIN = "mcp client without elicitation"
    HTTP = "http"

    async def mounts(self, server: FastMCP) -> bool:
        """The surface lists every verb of `server`, the eliciting ones too: nothing is dropped because a feature may be missing."""
        names = {t.name for t in await server.list_tools()}
        if self is Surface.HTTP:
            await verbs.mount(server)  # never refused
            spec = json.loads(await verbs.document(server))
            return {op["operationId"] for path in spec["paths"].values() for op in path.values()} == names
        async with self._client(server) as client:
            return {t.name for t in await client.list_tools()} == names

    async def call(self, server: FastMCP, verb: str, arguments: JsonObject | None = None) -> Outcome:
        """One call; a failure is an `Outcome`, never an exception. HTTP is `server.call_tool` with no MCP session, as the routes do."""
        if self is Surface.HTTP:
            try:
                await server.call_tool(verb, arguments or {})
            except Exception as exc:  # noqa: BLE001 - every failure of a call is classified
                return Outcome(ok=False, code=classify(exc).code)
            return Outcome(ok=True, code=None)
        async with self._client(server) as client:
            result = await client.call_tool(verb, arguments or {}, raise_on_error=False)
        return Outcome(ok=not result.is_error, code=None)

    def _client(self, server: FastMCP) -> Client[FastMCPTransport]:
        return Client(server, elicitation_handler=_accept if self is Surface.MCP_ELICITING else None)
