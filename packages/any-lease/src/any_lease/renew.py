"""Keep a TTL claim alive: renew it on a beat while a piece of work runs, and record what the renewals said.

For a claim whose holder is elsewhere and that expires after ``ttl`` seconds unless renewed (a tracker's task claim, a remote
lock), not the flock leases of :mod:`any_lease.leases`, which end only with their holder. The renewal itself is the caller's
``beat``: it returns :attr:`Beat.HELD` (renewed), :attr:`Beat.LOST` (the claim is gone) or :attr:`Beat.UNRENEWED` (unknown: it
could not tell). Nothing here acts on a loss: a lost claim stops the renewing, never the work, and nothing releases or re-claims.
What to do about :class:`Word` is the caller's.

The lapse is judged conservatively, from ``ttl`` as the caller states it: a held beat renewed the lease no earlier than its *start*,
and the lease may have lapsed before it when the beat ended a whole ``ttl`` after the previous held beat began (two failed beats
in a row, then a held one, read as a lapse); :meth:`KeepAlive.word` judges again at the time it is asked.

:class:`KeepAlive` drives a sync beat from a daemon thread (:func:`keeping`); :class:`AsyncKeepAlive` drives an async beat as a
task (:func:`akeeping`). Both share the record, the clock is injected.
"""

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
    """What one renewal found."""

    HELD = "held"  # renewed
    LOST = "lost"  # the claim is gone
    UNRENEWED = "unrenewed"  # unknown: the renewal could not tell


class Word(StrEnum):
    """What the renewals so far add up to."""

    HELD = "held"  # at least one renewal held and no lapse is possible
    LOST = "lost"  # some renewal found the claim gone
    UNRENEWED = "unrenewed"  # never renewed, or the lease may have lapsed
    FAULT = "fault"  # the beat itself raised; renewing ended


class StopEvent(Protocol):
    """``threading.Event`` as the renewing thread uses it: ``wait`` returns True once ``set`` was called."""

    def wait(self, timeout: float) -> bool: ...

    def set(self) -> None: ...


type Heartbeat = Callable[[], Beat]  # one renewal: HELD, LOST or UNRENEWED
type AsyncHeartbeat = Callable[[], Awaitable[Beat]]


class _Record:
    """The renewal state of one claim, shared by the work's thread and the renewing one under one lock."""

    def __init__(self, ttl: float, every: float | None, clock: Callable[[], float]) -> None:
        if ttl <= 0:
            msg = f"ttl must be positive, got {ttl}"
            raise ValueError(msg)
        self.ttl, self.every, self._clock = ttl, ttl / 3 if every is None else every, clock
        self._lock = threading.Lock()
        self._since = clock()  # the start of the last held beat; before any, this keep-alive's start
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
        """``LOST`` if any renewal said so; else ``FAULT``; else ``UNRENEWED`` if none ever held or the lease may have lapsed
        (judged at each beat and again now); else ``HELD``."""
        now = self._clock()
        with self._lock:
            if self._lost:
                return Word.LOST
            if self._faulted:
                return Word.FAULT
            lapsed = self._lapsed or now - self._since >= self.ttl
            return Word.HELD if self._held and not lapsed else Word.UNRENEWED


class KeepAlive(_Record):
    """Renewals of one claim by a sync ``beat``. ``every`` defaults to a third of ``ttl``."""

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
        """One renewal, recorded. Any exception from ``beat`` is kept as a fault, never raised (the thread body calls this)."""
        try:
            start = self._clock()
            beat = self._beat()
            end = self._clock()
        except Exception:  # noqa: BLE001 - any fault in the caller's beat is kept as a FAULT word; the renewing ends, the work goes on
            self._fault()
            return
        self._record(beat, start, end)

    def run(self) -> None:
        """The thread body: renew every ``every`` seconds until stopped, the claim is lost, or a renewal faulted."""
        while self._going() and not self._stop.wait(self.every):
            self.renew()

    def halt(self) -> None:
        self._stop.set()


class AsyncKeepAlive(_Record):
    """Renewals of one claim by an async ``beat``, run as a task (see :func:`akeeping`)."""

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
        """One renewal, recorded; an exception from ``beat`` (not a cancellation) is kept as a fault."""
        try:
            start = self._clock()
            beat = await self._beat()
            end = self._clock()
        except Exception:  # noqa: BLE001 - any fault in the caller's beat is kept as a FAULT word; the renewing ends, the work goes on
            self._fault()
            return
        self._record(beat, start, end)

    async def run(self) -> None:
        """The task body: renew every ``every`` seconds until cancelled, the claim is lost, or a renewal faulted."""
        while self._going():
            await self._sleep(self.every)
            await self.renew()


@contextlib.contextmanager
def keeping(alive: KeepAlive, *, join: float = 5.0) -> Generator[KeepAlive]:
    """Renew in a daemon thread for the block; afterwards stop it and wait at most ``join`` seconds (a daemon, so a beat hung
    past that cannot hold the caller's exit; its late result is recorded but changes nothing already read)."""
    thread = threading.Thread(target=alive.run, name="any-lease-renew", daemon=True)
    thread.start()
    try:
        yield alive
    finally:
        alive.halt()
        thread.join(join)


@contextlib.asynccontextmanager
async def akeeping(alive: AsyncKeepAlive) -> AsyncGenerator[AsyncKeepAlive]:
    """Renew in a task for the block; leaving it cancels the task and waits for it to end."""
    task = asyncio.ensure_future(alive.run())
    try:
        yield alive
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)


__all__ = ["AsyncHeartbeat", "AsyncKeepAlive", "Beat", "Heartbeat", "KeepAlive", "StopEvent", "Word", "akeeping", "keeping"]
