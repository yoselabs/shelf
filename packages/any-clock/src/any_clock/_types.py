"""The two injected seams every waiting helper takes: a monotonic reading and a wait."""

from __future__ import annotations

from collections.abc import Awaitable, Callable

Clock = Callable[[], float]
"""A monotonic seconds reading (`time.monotonic`, or a fake)."""

Wait = Callable[[float], Awaitable[None]]
"""Wait up to this many seconds, then return. `asyncio.sleep`, `event_wait(event)`, or a fake that advances a fake clock."""
