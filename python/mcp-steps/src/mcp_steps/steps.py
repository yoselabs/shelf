from __future__ import annotations

import json
from typing import TYPE_CHECKING

from pytest_bdd import given, parsers, when

if TYPE_CHECKING:
    from mcp_steps import McpWorld

ACTOR = r"(?P<actor>the agent|someone else)"


@given(parsers.re(ACTOR + r' calls "(?P<tool>[^"]+)" with:'))
@when(parsers.re(ACTOR + r' calls "(?P<tool>[^"]+)" with:'))
def an_actor_calls_a_tool_with(mcp_world: McpWorld, actor: str, tool: str, docstring: str) -> None:
    mcp_world.call(tool, mcp_world.prepare(tool, json.loads(docstring)), actor=actor)
