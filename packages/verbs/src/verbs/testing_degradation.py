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
    code: str | None


async def _accept(*_: object) -> dict[str, str]:
    return {"value": "yes"}


class Surface(StrEnum):
    MCP_ELICITING = "mcp client with elicitation"
    MCP_PLAIN = "mcp client without elicitation"
    HTTP = "http"

    async def mounts(self, server: FastMCP) -> bool:
        names = {t.name for t in await server.list_tools()}
        if self is Surface.HTTP:
            await verbs.mount(server)
            spec = json.loads(await verbs.document(server))
            return {op["operationId"] for path in spec["paths"].values() for op in path.values()} == names
        async with self._client(server) as client:
            return {t.name for t in await client.list_tools()} == names

    async def call(self, server: FastMCP, verb: str, arguments: JsonObject | None = None) -> Outcome:
        if self is Surface.HTTP:
            try:
                await server.call_tool(verb, arguments or {})
            except Exception as exc:  # noqa: BLE001
                return Outcome(ok=False, code=classify(exc).code)
            return Outcome(ok=True, code=None)
        async with self._client(server) as client:
            result = await client.call_tool(verb, arguments or {}, raise_on_error=False)
        return Outcome(ok=not result.is_error, code=None)

    def _client(self, server: FastMCP) -> Client[FastMCPTransport]:
        return Client(server, elicitation_handler=_accept if self is Surface.MCP_ELICITING else None)
