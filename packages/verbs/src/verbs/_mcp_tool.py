"""One verb as an MCP tool: shared options, surface tag, error guard, lean schema, and the output schema an `Outcome` keeps."""

from __future__ import annotations

from typing import TYPE_CHECKING

from verbs._invoke import tagged
from verbs._outcome import returns_outcome
from verbs._schema import lean
from verbs._shared_params import with_shared

if TYPE_CHECKING:
    from fastmcp.tools import FunctionTool

    from verbs._wire import ErrorWire


def mcp_tool(tool: FunctionTool, surface: str, wire: ErrorWire, shared: object | None) -> FunctionTool:
    """`tool` as the server advertises and runs it."""
    schema = tool.output_schema if returns_outcome(tool.fn) else None  # an agent reads the exit code: its schema stays
    if shared is not None:
        tool = with_shared(tool, shared)
    guarded = wire.guard(tagged(tool.fn, surface))
    return tool.model_copy(update={"fn": guarded, "parameters": lean(tool.parameters), "output_schema": schema})
