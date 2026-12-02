"""Declare a verb once: FastMCP's own stamp, with the four hints required and the surfaces as tags."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, TypeVar

if TYPE_CHECKING:
    from collections.abc import Callable

Surface = str
#: The surfaces verbs projects itself; an app may name others (`App(surfaces=...)`) and read them with `App.tools(surface=)`.
SURFACES: tuple[str, ...] = ("mcp", "cli", "api")
TAG = "surface:"
GROUP_TAG = "group:"
STAMP = "__verbs__"
#: A verb's own switches ride as tags on the registry's tool; they are never advertised.
NOCACHE_TAG = "verbs:nocache"
INTERNAL_PREFIXES = (TAG, GROUP_TAG, "verbs:")

_F = TypeVar("_F", bound="Callable[..., Any]")  # Any: a verb's parameters and result are of any type


def surface_tags(surfaces: tuple[Surface, ...]) -> set[str]:
    """The tags that mount a verb on `surfaces`; none at all is refused (a name the app does not know is refused at `App.tools()`)."""
    if not surfaces:
        msg = f"surfaces must list at least one surface (the built-ins are {', '.join(map(repr, SURFACES))})"
        raise ValueError(msg)
    return {f"{TAG}{s}" for s in surfaces}


@dataclass(frozen=True, slots=True)
class Declared:
    """What `read` and `write` stamp on a function; `App.add` turns it into a registry tool. Importing it imports no FastMCP."""

    name: str | None
    title: str | None
    description: str | None
    tags: frozenset[str]
    read_only: bool
    destructive: bool
    idempotent: bool
    open_world: bool

    def annotations(self) -> Any:  # Any: mcp's ToolAnnotations, imported on use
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
    """A verb that only reads: read-only, not destructive, idempotent. `open_world` says whether it reaches beyond this app's own data.

    `cache=False` says its answer changes without a write (health, a clock): the API sends no `ETag` for it and never a 304.
    """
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


def is_read(verb: Any) -> bool:  # Any: a declared function, a bound method, or a registered tool
    """Whether a verb only reads: from its function's declaration, or from a registered tool's annotations."""
    declared = getattr(verb, STAMP, None)
    if declared is not None:
        return bool(declared.read_only)
    return bool(getattr(getattr(verb, "annotations", None), "readOnlyHint", False))


def group_of(tool: Any) -> str | None:  # Any: a registered tool
    """The group a tool was added under (`App.add(group=)`), or `None` when it is flat."""
    return next((t.removeprefix(GROUP_TAG) for t in tool.tags if t.startswith(GROUP_TAG)), None)
