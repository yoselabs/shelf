"""The one registration check: every tool on a server declares all four hints, whoever registered it."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Sequence

    from fastmcp import FastMCP
    from fastmcp.tools import Tool

HINTS = ("readOnlyHint", "destructiveHint", "idempotentHint", "openWorldHint")


class DeclarationError(Exception):
    """The root of what the app's own declarations get wrong, raised at build time before any request."""


class UndeclaredToolError(DeclarationError):
    """A registered tool leaves a hint unset; MCP would default it silently."""


class ForeignToolError(DeclarationError):
    """The registry holds a tool that was not declared through `App.add` or `App.include`: there is one way to add a verb."""


class UnknownSurfaceError(DeclarationError):
    """A verb names a surface the app has not declared."""


class UngroupedToolError(DeclarationError):
    """A flat tool is named like a verb of an existing group: it belongs in that group."""


class DuplicateToolError(DeclarationError):
    """Two verbs end up with one name on a surface (after `shape` renamed them): one would shadow the other."""


def require_unique(seen: set[str], name: str, surface: str) -> None:
    """Add ``name`` to ``seen``; raise `DuplicateToolError` when it is already there."""
    if name in seen:
        msg = f"two verbs are named {name!r} on the {surface} surface; rename one in `shape` or its declaration"
        raise DuplicateToolError(msg)
    seen.add(name)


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


def require_known_surfaces(tools: Sequence[Tool], extra: Sequence[str] = ()) -> None:
    """Raise `UnknownSurfaceError` for a `surface:` tag that is neither built in nor declared by the app."""
    from verbs._declare import SURFACES, TAG  # noqa: PLC0415

    known = {*SURFACES, *extra}
    problems = sorted(
        {
            f"{tool.name} ({tag.removeprefix(TAG)!r})"
            for tool in tools
            for tag in tool.tags
            if tag.startswith(TAG) and tag.removeprefix(TAG) not in known
        }
    )
    if problems:
        msg = f"verbs on a surface the app does not know: {', '.join(problems)}; declare it with App(surfaces=...)"
        raise UnknownSurfaceError(msg)
