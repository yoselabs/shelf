"""The one registration check: every tool on a server declares all four hints, whoever registered it."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Sequence

    from fastmcp import FastMCP
    from fastmcp.tools import Tool

HINTS = ("readOnlyHint", "destructiveHint", "idempotentHint", "openWorldHint")


class UndeclaredToolError(Exception):
    """A registered tool leaves a hint unset; MCP would default it silently."""


class UngroupedToolError(Exception):
    """A flat tool is named like a verb of an existing group: it belongs in that group."""


def require_grouped(tools: Sequence[Tool]) -> None:
    """Raise `UngroupedToolError` for a tool with no group whose name starts with `<group>_` of a group that exists."""
    groups = {t.removeprefix("group:") for tool in tools for t in tool.tags if t.startswith("group:")}
    problems = [
        f"{tool.name} (group {group!r})"
        for tool in tools
        if not any(t.startswith("group:") for t in tool.tags)
        for group in sorted(groups)
        if tool.name.startswith(f"{group}_")
    ]
    if problems:
        message = "tools named like a verb of a group but registered flat: " + ", ".join(problems) + "; add them with group=<name>"
        raise UngroupedToolError(message)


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
