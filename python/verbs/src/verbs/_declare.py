from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, TypeVar

if TYPE_CHECKING:
    from collections.abc import Callable

    from fastmcp.tools import Tool
    from mcp.types import ToolAnnotations

Surface = str
SURFACES: tuple[str, ...] = ("mcp", "cli", "api")
TAG = "surface:"
GROUP_TAG = "group:"
STAMP = "__verbs__"
NOCACHE_TAG = "verbs:nocache"
INTERNAL_PREFIXES = (TAG, GROUP_TAG, "verbs:")
UNBOUND = "__unbound__"

_F = TypeVar("_F", bound="Callable[..., object]")


def surface_tags(surfaces: tuple[Surface, ...]) -> set[str]:
    if not surfaces:
        msg = f"surfaces must list at least one surface (the built-ins are {', '.join(map(repr, SURFACES))})"
        raise ValueError(msg)
    return {f"{TAG}{s}" for s in surfaces}


@dataclass(frozen=True, slots=True)
class Declared:
    name: str | None
    title: str | None
    description: str | None
    tags: frozenset[str]
    read_only: bool
    destructive: bool
    idempotent: bool
    open_world: bool

    def annotations(self) -> ToolAnnotations:
        from mcp.types import ToolAnnotations  # noqa: PLC0415

        return ToolAnnotations(
            title=self.title,
            readOnlyHint=self.read_only,
            destructiveHint=self.destructive,
            idempotentHint=self.idempotent,
            openWorldHint=self.open_world,
        )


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
    cache: bool = True,
) -> Callable[[_F], _F]:
    declared = Declared(
        name=name,
        title=title,
        description=description,
        tags=frozenset(surface_tags(surfaces) | ({NOCACHE_TAG} if not cache else set())),
        read_only=read_only,
        destructive=destructive,
        idempotent=idempotent,
        open_world=open_world,
    )

    def stamp(fn: _F) -> _F:
        setattr(fn, STAMP, declared)
        return fn

    return stamp


def read(
    *,
    open_world: bool,
    name: str | None = None,
    title: str | None = None,
    description: str | None = None,
    surfaces: tuple[Surface, ...] = SURFACES,
    cache: bool = True,
) -> Callable[[_F], _F]:
    return _verb(
        read_only=True,
        destructive=False,
        idempotent=True,
        open_world=open_world,
        name=name,
        title=title,
        description=description,
        surfaces=surfaces,
        cache=cache,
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


def is_read(verb: object) -> bool:
    declared = getattr(verb, STAMP, None)
    if declared is not None:
        return bool(declared.read_only)
    return bool(getattr(getattr(verb, "annotations", None), "readOnlyHint", False))


def group_of(tool: Tool) -> str | None:
    return next((t.removeprefix(GROUP_TAG) for t in tool.tags if t.startswith(GROUP_TAG)), None)
