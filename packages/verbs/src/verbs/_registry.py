from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Sequence

    from fastmcp import FastMCP
    from fastmcp.tools import Tool

HINTS = ("readOnlyHint", "destructiveHint", "idempotentHint", "openWorldHint")


class DeclarationError(Exception):
    pass


class UnboundVerbError(DeclarationError):
    pass


class UndeclaredToolError(DeclarationError):
    pass


class ForeignToolError(DeclarationError):
    pass


class UnknownSurfaceError(DeclarationError):
    pass


class UngroupedToolError(DeclarationError):
    pass


class DuplicateToolError(DeclarationError):
    pass


def require_unique(seen: set[str], name: str, surface: str) -> None:
    if name in seen:
        msg = f"two verbs are named {name!r} on the {surface} surface; rename one in `shape` or its declaration"
        raise DuplicateToolError(msg)
    seen.add(name)


def require_grouped(tools: Sequence[Tool]) -> None:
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
