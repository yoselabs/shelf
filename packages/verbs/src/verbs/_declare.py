"""Declare a verb once: FastMCP's own stamp, with the four hints required and the surfaces as tags."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Literal, TypeVar

if TYPE_CHECKING:
    from collections.abc import Callable

Surface = Literal["mcp", "cli", "api"]
SURFACES: tuple[Surface, ...] = ("mcp", "cli", "api")
TAG = "surface:"

_F = TypeVar("_F", bound="Callable[..., Any]")  # Any: a verb's parameters and result are of any type


def surface_tags(surfaces: tuple[Surface, ...]) -> set[str]:
    """The tags that mount a verb on `surfaces`; an unknown name or none at all is refused."""
    unknown = [s for s in surfaces if s not in SURFACES]
    if unknown or not surfaces:
        msg = f"surfaces must list at least one of {', '.join(map(repr, SURFACES))}; got {surfaces!r}"
        raise ValueError(msg)
    return {f"{TAG}{s}" for s in surfaces}


def _verb(
    *,
    read_only: bool,
    destructive: bool,
    idempotent: bool,
    open_world: bool,
    name: str | None,
    title: str | None,
    description: str | None,
    surfaces: tuple[Surface, ...],
) -> Callable[[_F], _F]:
    from fastmcp.tools import tool  # noqa: PLC0415 - `import verbs` must not import fastmcp
    from mcp.types import ToolAnnotations  # noqa: PLC0415

    annotations = ToolAnnotations(readOnlyHint=read_only, destructiveHint=destructive, idempotentHint=idempotent, openWorldHint=open_world)
    stamp: Callable[[_F], _F] = tool(name=name, title=title, description=description, tags=surface_tags(surfaces), annotations=annotations)
    return stamp


def read(
    *,
    open_world: bool,
    name: str | None = None,
    title: str | None = None,
    description: str | None = None,
    surfaces: tuple[Surface, ...] = SURFACES,
) -> Callable[[_F], _F]:
    """A verb that only reads: read-only, not destructive, idempotent. `open_world` says whether it reaches beyond this app's own data."""
    return _verb(
        read_only=True,
        destructive=False,
        idempotent=True,
        open_world=open_world,
        name=name,
        title=title,
        description=description,
        surfaces=surfaces,
    )


def write(
    *,
    destructive: bool,
    idempotent: bool,
    open_world: bool,
    name: str | None = None,
    title: str | None = None,
    description: str | None = None,
    surfaces: tuple[Surface, ...] = SURFACES,
) -> Callable[[_F], _F]:
    """A verb that changes something. All three flags are required: nothing is defaulted."""
    return _verb(
        read_only=False,
        destructive=destructive,
        idempotent=idempotent,
        open_world=open_world,
        name=name,
        title=title,
        description=description,
        surfaces=surfaces,
    )
