from __future__ import annotations

import contextlib
from typing import TYPE_CHECKING, Generic, TypeVar

if TYPE_CHECKING:
    from collections.abc import Callable, Generator

_E = TypeVar("_E")


class EventBus(Generic[_E]):
    def __init__(self) -> None:
        self._subscribers: list[Callable[[_E], None]] = []

    def subscribe(self, callback: Callable[[_E], None]) -> Callable[[], None]:
        self._subscribers.append(callback)

        def unsubscribe() -> None:
            with contextlib.suppress(ValueError):
                self._subscribers.remove(callback)

        return unsubscribe

    @contextlib.contextmanager
    def subscribed(self, callback: Callable[[_E], None]) -> Generator[None]:
        unsubscribe = self.subscribe(callback)
        try:
            yield
        finally:
            unsubscribe()

    def publish(self, event: _E) -> None:
        for callback in tuple(self._subscribers):
            callback(event)

    def __len__(self) -> int:
        return len(self._subscribers)


__all__ = ["EventBus"]
