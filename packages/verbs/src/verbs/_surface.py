"""Which surface runs the verb now, and a parameter that belongs to some surfaces only."""

from __future__ import annotations

from contextvars import ContextVar

_CURRENT: ContextVar[str | None] = ContextVar("verbs_surface", default=None)


def surface() -> str | None:
    """The surface (`"mcp"`, `"cli"`, `"api"`, or the app's own) running the verb that asks; `None` outside a call."""
    return _CURRENT.get()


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
