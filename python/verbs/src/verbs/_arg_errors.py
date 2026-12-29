from __future__ import annotations

from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, override

from fastmcp.server.middleware import Middleware
from pydantic import ValidationError

if TYPE_CHECKING:
    from collections.abc import Callable

    import mcp.types as mt
    from fastmcp.server.middleware import CallNext, MiddlewareContext
    from fastmcp.tools import ToolResult

STALE_TOOL_LIST_HINT = (
    "your client's tool list is older than this server's: reconnect the MCP server to refresh it "
    "(in Claude Code: /mcp), then call again without this argument"
)

_UNKNOWN_TYPES = frozenset({"unexpected_keyword_argument", "extra_forbidden"})


@dataclass(frozen=True)
class ArgumentFault:
    tool: str
    argument: str
    reason: str
    unknown: bool
    takes: tuple[str, ...] = ()

    @property
    def message(self) -> str:
        if self.unknown:
            takes = f"; it takes {', '.join(self.takes)}" if self.takes else ""
            return f"{self.tool} has no argument {self.argument!r}{takes}"
        return f"{self.argument}: {self.reason}"

    @property
    def hint(self) -> str | None:
        return STALE_TOOL_LIST_HINT if self.unknown else None


def argument_fault(exc: BaseException, tool: str) -> ArgumentFault | None:
    found: BaseException | None = exc
    while found is not None and not isinstance(found, ValidationError):
        found = found.__cause__ or found.__context__
    if not isinstance(found, ValidationError) or not found.errors():
        return None
    errors = found.errors()
    first = next((e for e in errors if e["type"] in _UNKNOWN_TYPES), errors[0])
    argument = ".".join(str(part) for part in first["loc"]) or "arguments"
    return ArgumentFault(tool=tool, argument=argument, reason=first["msg"], unknown=first["type"] in _UNKNOWN_TYPES)


class ArgumentErrorMiddleware(Middleware):
    def __init__(self, to_result: Callable[[ArgumentFault], ToolResult]) -> None:
        self._to_result = to_result

    @override
    async def on_call_tool(
        self, context: MiddlewareContext[mt.CallToolRequestParams], call_next: CallNext[mt.CallToolRequestParams, ToolResult]
    ) -> ToolResult:
        try:
            return await call_next(context)
        except Exception as exc:
            fault = argument_fault(exc, context.message.name)
            if fault is None:
                raise
            return self._to_result(replace(fault, takes=await _takes(context)))


async def _takes(context: MiddlewareContext[mt.CallToolRequestParams]) -> tuple[str, ...]:
    try:
        tool = await context.fastmcp_context.fastmcp.get_tool(context.message.name)  # type: ignore[union-attr]
    except Exception:  # noqa: BLE001
        return ()
    return tuple(tool.parameters.get("properties", {})) if tool is not None else ()
