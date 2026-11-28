"""A wake signal: a feeder says "new work", idle drain workers claim now instead of after their poll."""

from __future__ import annotations

import asyncio


class Wake:
    """Level-safe: a notify between a worker's failed claim and its sleep is not lost (the worker compares generations).

    Use it on the event loop that runs the drain (``notify`` is not thread-safe); ``poll_s`` stays the backstop.
    """

    def __init__(self) -> None:
        self._generation = 0
        self._waiters: set[asyncio.Future[None]] = set()

    @property
    def generation(self) -> int:
        return self._generation

    def notify(self) -> None:
        self._generation += 1
        for waiter in self._waiters:
            if not waiter.done():
                waiter.set_result(None)

    def next(self, seen: int) -> asyncio.Future[None]:
        """A future that is done once ``notify`` has run since generation ``seen``."""
        waiter: asyncio.Future[None] = asyncio.get_running_loop().create_future()
        if self._generation != seen:
            waiter.set_result(None)
        else:
            self._waiters.add(waiter)
            waiter.add_done_callback(self._waiters.discard)
        return waiter
