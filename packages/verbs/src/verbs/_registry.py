"""The one registration check: every tool on a server declares all four hints, whoever registered it."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from fastmcp import FastMCP

HINTS = ("readOnlyHint", "destructiveHint", "idempotentHint", "openWorldHint")


class UndeclaredToolError(Exception):
    """A registered tool leaves a hint unset; MCP would default it silently."""


async def require_declared(server: FastMCP) -> None:
    """Raise `UndeclaredToolError` naming every tool that lacks a hint and the hints it lacks."""
    problems: list[str] = []
    for tool in await server.list_tools():
        annotations = tool.annotations
        missing = [h for h in HINTS if annotations is None or getattr(annotations, h, None) is None]
        if missing:
            problems.append(f"{tool.name}: {', '.join(missing)}")
    if problems:
        msg = "tools without explicit hints (declare each with verbs.read or verbs.write): " + "; ".join(problems)
        raise UndeclaredToolError(msg)
