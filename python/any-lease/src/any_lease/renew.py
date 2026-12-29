from __future__ import annotations

import asyncio
import contextlib
import threading
import time
from enum import StrEnum
from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator, Awaitable, Callable, Generator


class Beat(StrEnum):
    HELD = "held"
    LOST = "lost"
    UNRENEWED = "unrenewed"


class Word(StrEnum):
    HELD = "held"
    LOST = "lost"
    UNRENEWED = "unrenewed"
    FAULT = "fault"


class StopEvent(Protocol):
    def wait(self, timeout: float) -> bool: ...

    def set(self) -> None: ...


type Heartbeat = Callable[[], Beat]
type AsyncHeartbeat = Callable[[], Awaitable[Beat]]


class _Record:
    def __init__(self, ttl: float, every: float | None, clock: Callable[[], float]) -> None:
        if ttl <= 0:
            msg = f"ttl must be positive, got {ttl}"
            raise ValueError(msg)
        self.ttl, self.every, self._clock = ttl, ttl / 3 if every is None else every, clock
        self._lock = threading.Lock()
        self._since = clock()
        self._held = self._lost = self._faulted = self._lapsed = False

    def _record(self, beat: Beat, start: float, end: float) -> None:
        with self._lock:
            if end - self._since >= self.ttl:
                self._lapsed = True
            if beat is Beat.HELD:
                self._since, self._held = start, True
            elif beat is Beat.LOST:
                self._lost = True

    def _fault(self) -> None:
        with self._lock:
            self._faulted = True

    def _going(self) -> bool:
        with self._lock:
            return not (self._lost or self._faulted)

    def word(self) -> Word:
        now = self._clock()
        with self._lock:
            if self._lost:
                return Word.LOST
            if self._faulted:
                return Word.FAULT
            lapsed = self._lapsed or now - self._since >= self.ttl
            return Word.HELD if self._held and not lapsed else Word.UNRENEWED


class KeepAlive(_Record):
    def __init__(
        self,
        beat: Heartbeat,
        *,
        ttl: float,
        every: float | None = None,
        clock: Callable[[], float] = time.monotonic,
        stop: StopEvent | None = None,
    ) -> None:
        super().__init__(ttl, every, clock)
        self._beat, self._stop = beat, threading.Event() if stop is None else stop

    def renew(self) -> None:
        try:
            start = self._clock()
            beat = self._beat()
            end = self._clock()
        except Exception:  # noqa: BLE001
            self._fault()
            return
        self._record(beat, start, end)

    def run(self) -> None:
        while self._going() and not self._stop.wait(self.every):
            self.renew()

    def halt(self) -> None:
        self._stop.set()


class AsyncKeepAlive(_Record):
    def __init__(
        self,
        beat: AsyncHeartbeat,
        *,
        ttl: float,
        every: float | None = None,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], Awaitable[object]] = asyncio.sleep,
    ) -> None:
        super().__init__(ttl, every, clock)
        self._beat, self._sleep = beat, sleep

    async def renew(self) -> None:
        try:
            start = self._clock()
            beat = await self._beat()
            end = self._clock()
        except Exception:  # noqa: BLE001
            self._fault()
            return
        self._record(beat, start, end)

    async def run(self) -> None:
        while self._going():
            await self._sleep(self.every)
            await self.renew()


@contextlib.contextmanager
def keeping(alive: KeepAlive, *, join: float = 5.0) -> Generator[KeepAlive]:
    thread = threading.Thread(target=alive.run, name="any-lease-renew", daemon=True)
    thread.start()
    try:
        yield alive
    finally:
        alive.halt()
        thread.join(join)


@contextlib.asynccontextmanager
async def akeeping(alive: AsyncKeepAlive) -> AsyncGenerator[AsyncKeepAlive]:
    task = asyncio.ensure_future(alive.run())
    try:
        yield alive
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)


__all__ = ["AsyncHeartbeat", "AsyncKeepAlive", "Beat", "Heartbeat", "KeepAlive", "StopEvent", "Word", "akeeping", "keeping"]
