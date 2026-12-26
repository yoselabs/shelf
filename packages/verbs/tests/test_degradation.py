from __future__ import annotations

import pytest
from fastmcp import Context, FastMCP
from mcp.shared.exceptions import McpError
from mcp.types import ErrorData
from verbs.testing_degradation import Outcome, Surface

CHANGES = {"readOnlyHint": False, "destructiveHint": False, "idempotentHint": False, "openWorldHint": False}


@pytest.fixture
def server() -> FastMCP:
    app = FastMCP("demo")

    async def elicits(ctx: Context) -> str:
        await ctx.elicit("sure?", response_type=str)
        return "asked"

    async def mcp_error() -> str:
        raise McpError(ErrorData(code=-32601, message="Elicitation not supported"))

    async def runtime_error() -> str:
        msg = "session is not available because the MCP session has not been established yet"
        raise RuntimeError(msg)

    async def plain() -> str:
        return "plain"

    for fn in (elicits, mcp_error, runtime_error, plain):
        app.tool(fn, output_schema=None, annotations=CHANGES)
    return app


@pytest.mark.parametrize("verb", ["elicits", "mcp_error", "runtime_error", "plain"])
@pytest.mark.parametrize("surface", list(Surface))
async def test_the_feature_the_surface_lacks_fails_that_call_and_never_the_mount(server: FastMCP, verb: str, surface: Surface) -> None:
    assert await surface.mounts(server)
    outcome = await surface.call(server, verb)
    if verb == "plain":
        assert outcome == Outcome(ok=True, code=None)
    elif surface is Surface.HTTP:
        assert outcome == Outcome(ok=False, code="elicitation_unavailable")
    elif surface is Surface.MCP_ELICITING and verb == "elicits":
        assert outcome == Outcome(ok=True, code=None)
    else:
        assert not outcome.ok
