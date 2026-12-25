from __future__ import annotations

from contextvars import ContextVar
from typing import Any

_CURRENT: ContextVar[str | None] = ContextVar("verbs_surface", default=None)
_SHARED: ContextVar[object | None] = ContextVar("verbs_shared", default=None)


def surface() -> str | None:
    return _CURRENT.get()


def shared() -> Any:  # pyrefly: ignore[explicit-any]
    return _SHARED.get()


class in_shared:  # noqa: N801
    __slots__ = ("_obj", "_token")

    def __init__(self, obj: object | None) -> None:
        self._obj = obj

    def __enter__(self) -> None:
        self._token = _SHARED.set(self._obj)

    def __exit__(self, *_: object) -> None:
        _SHARED.reset(self._token)


class in_surface:  # noqa: N801
    __slots__ = ("_name", "_token")

    def __init__(self, name: str) -> None:
        self._name = name

    def __enter__(self) -> None:
        self._token = _CURRENT.set(self._name)

    def __exit__(self, *_: object) -> None:
        _CURRENT.reset(self._token)


class Only:
    __slots__ = ("surfaces",)

    def __init__(self, *surfaces: str) -> None:
        if not surfaces:
            msg = "Only() names at least one surface"
            raise ValueError(msg)
        self.surfaces = surfaces

    def __repr__(self) -> str:
        return f"Only{self.surfaces!r}"
