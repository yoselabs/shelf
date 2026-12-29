from __future__ import annotations

from collections.abc import Awaitable, Callable

Clock = Callable[[], float]

Wait = Callable[[float], Awaitable[None]]
