"""Which surface runs the verb now, and a parameter that belongs to some surfaces only."""

from __future__ import annotations

from contextvars import ContextVar
from typing import Any

_CURRENT: ContextVar[str | None] = ContextVar("verbs_surface", default=None)
_SHARED: ContextVar[object | None] = ContextVar("verbs_shared", default=None)


def surface() -> str | None:
    """The surface (`"mcp"`, `"cli"`, `"api"`, or the app's own) running the verb that asks; `None` outside a call."""
    return _CURRENT.get()


def shared() -> Any:  # pyrefly: ignore[explicit-any]  # boundary: the app's own `shared` class, which the caller knows and verbs does not
    """The `shared` instance the command line built (`app.cli(shared=Cls)`), for a hook or a verb that needs it.

    `None` outside a CLI run.
    """
    return _SHARED.get()


class in_shared:  # noqa: N801 - used as `with in_shared(obj):`, like a function
    """Run a call with `obj` as the CLI's shared options."""

    __slots__ = ("_obj", "_token")

    def __init__(self, obj: object | None) -> None:
        self._obj = obj

    def __enter__(self) -> None:
        self._token = _SHARED.set(self._obj)

    def __exit__(self, *_: object) -> None:
        _SHARED.reset(self._token)


class in_surface:  # noqa: N801 - used as `with in_surface(name):`, like a function
    """Run a call as `name`."""

    __slots__ = ("_name", "_token")

    def __init__(self, name: str) -> None:
        self._name = name

    def __enter__(self) -> None:
        self._token = _CURRENT.set(self._name)

    def __exit__(self, *_: object) -> None:
        _CURRENT.reset(self._token)


class Only:
    """`Annotated[str, verbs.Only("cli")] = "x"`: the parameter exists on those surfaces only (it needs a default)."""

    __slots__ = ("surfaces",)

    def __init__(self, *surfaces: str) -> None:
        if not surfaces:
            msg = "Only() names at least one surface"
            raise ValueError(msg)
        self.surfaces = surfaces

    def __repr__(self) -> str:
        return f"Only{self.surfaces!r}"
