"""Async poll-diff-publish: read a source on an interval, tell every subscriber only what changed.

Transport-free: this module knows nothing of HTTP or server-sent events (see :mod:`event_bus.sse` for the framing).
Stdlib only.

The protocol a subscriber sees, in order of life:

- the first subscriber takes the baseline at once (so nothing between its connection and the next poll is lost);
  with nobody subscribed the baseline is forgotten and the poller stops;
- a change arrives as :class:`Upsert`, :class:`Gone` or :class:`Row`;
- a read that raises is told once as :class:`Error` (never shown stale), and the poller carries on;
- when the read works again every subscriber gets :class:`Resync`: what it holds may be stale, reload it;
- a subscriber that cannot keep up is dropped (its iteration ends); it reconnects and reloads;
- more than ``max_subscribers`` is refused with :class:`TooManySubscribers`.
"""

from __future__ import annotations

import asyncio
import contextlib
from collections import Counter
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Generic, Protocol, TypeAlias, TypeVar

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator, AsyncIterator, Awaitable, Callable, Hashable, Iterable, Mapping

_T = TypeVar("_T")
_K = TypeVar("_K", bound="Hashable")
_V = TypeVar("_V")


class _Closed:
    """The end-of-subscription marker in a queue."""


_CLOSED = _Closed()


@dataclass(frozen=True)
class Upsert:
    """``key`` is new or its ``value`` changed (compared by ``==``, so values need equality)."""

    key: Hashable
    value: object


@dataclass(frozen=True)
class Gone:
    """``key`` is no longer in the source."""

    key: Hashable


@dataclass(frozen=True)
class Row:
    """One line that was not in the tail before."""

    row: Hashable


@dataclass(frozen=True)
class Error:
    """The source could not be read; told once per distinct text."""

    text: str


@dataclass(frozen=True)
class Resync:
    """The source can be read again after an :class:`Error`: reload everything."""


Event: TypeAlias = Upsert | Gone | Row | Error | Resync


class EventBusError(Exception):
    """Root of every exception this package raises."""


class ReadFailed(EventBusError):
    """Raised by a read to fail with exactly this text (anything else is told as ``Type: message``)."""


class TooManySubscribers(EventBusError):
    """``max_subscribers`` are already listening."""


class Differ(Protocol):
    """Turns each read into events; holds what was last seen."""

    def compare(self, value: Any) -> list[Event]: ...

    def forget(self) -> None: ...


class Keyed(Generic[_K, _V]):
    """Diff a mapping: :class:`Upsert` for a new or changed key, :class:`Gone` for a vanished one."""

    def __init__(self) -> None:
        self._known: dict[_K, _V] | None = None

    def compare(self, value: Mapping[_K, _V]) -> list[Event]:
        known, self._known = self._known, dict(value)
        if known is None:
            return []
        changed: list[Event] = [Upsert(key, item) for key, item in value.items() if key not in known or known[key] != item]
        return changed + [Gone(key) for key in known if key not in value]

    def forget(self) -> None:
        self._known = None


class Tail(Generic[_K]):
    """Diff the rows of an append-only tail: a row is new when it stands more often than before.

    Identical rows are told apart by how often each stands in the tail (a multiset), so two equal lines of one second both arrive.
    """

    def __init__(self) -> None:
        self._seen: Counter[_K] | None = None

    def compare(self, value: Iterable[_K]) -> list[Event]:
        rows = tuple(value)
        before, self._seen = self._seen, Counter(rows)
        if before is None:
            return []
        running: Counter[_K] = Counter()
        found: list[Event] = []
        for row in rows:
            running[row] += 1
            if running[row] > before[row]:
                found.append(Row(row))
        return found

    def forget(self) -> None:
        self._seen = None


class Together:
    """Diff a tuple read by one diff per element, in order (a board and a log in one stream)."""

    def __init__(self, *diffs: Differ) -> None:
        self._diffs: tuple[Differ, ...] = diffs

    def compare(self, value: tuple[object, ...]) -> list[Event]:
        if len(value) != len(self._diffs):
            message = f"read gave {len(value)} parts for {len(self._diffs)} diffs"
            raise ValueError(message)
        return [event for diff, part in zip(self._diffs, value, strict=True) for event in diff.compare(part)]

    def forget(self) -> None:
        for diff in self._diffs:
            diff.forget()


class Subscription:
    """One listener's unsent events. Iterate it; the iteration ends when the subscriber is dropped or the hub closes."""

    def __init__(self, depth: int) -> None:
        self._queue: asyncio.Queue[Event | _Closed] = asyncio.Queue(depth)
        self.dropped = False

    def offer(self, event: Event) -> bool:
        """Queue ``event``; False (and the subscription is dropped) when it is full. The hub's call, not a listener's."""
        if self._queue.full():
            self._drop()
            return False
        self._queue.put_nowait(event)
        return True

    def _drop(self) -> None:
        """Forget what is unsent and end the iteration: the listener reconnects and reloads."""
        self.dropped = True
        while not self._queue.empty():
            self._queue.get_nowait()
        self._queue.put_nowait(_CLOSED)

    async def get(self) -> Event | None:
        """The next event; None once the subscription has ended."""
        item = await self._queue.get()
        if isinstance(item, _Closed):
            self._queue.put_nowait(item)
            return None
        return item

    async def __aiter__(self) -> AsyncIterator[Event]:
        while (event := await self.get()) is not None:
            yield event


class Snapshots(Generic[_T]):
    """Poll ``read`` every ``interval`` seconds while anyone listens; publish ``diff``'s events to every subscriber.

    ``read`` is async (wrap a blocking read in ``asyncio.to_thread``). ``depth`` is how many unsent events one subscriber may hold
    before it is dropped.
    """

    def __init__(
        self, read: Callable[[], Awaitable[_T]], diff: Differ, *, interval: float = 2.0, max_subscribers: int = 16, depth: int = 256
    ) -> None:
        self._read, self._diff = read, diff
        self._interval, self._max, self._depth = interval, max_subscribers, depth
        self._subscribers: list[Subscription] = []
        self._failure: str | None = None
        self._lock = asyncio.Lock()
        self._poller: asyncio.Task[None] | None = None

    def __len__(self) -> int:
        return len(self._subscribers)

    @contextlib.asynccontextmanager
    async def subscribe(self) -> AsyncGenerator[Subscription]:
        """Listen for the block. The first listener takes the baseline before this returns; the last one stops the poller."""
        if len(self._subscribers) >= self._max:
            message = f"{self._max} subscribers already listen"
            raise TooManySubscribers(message)
        subscription = Subscription(self._depth)
        first = not self._subscribers
        self._subscribers.append(subscription)
        try:
            if first:
                await self.poll()
            if self._poller is None:
                self._poller = asyncio.create_task(self._poll_forever())
            yield subscription
        finally:
            if subscription in self._subscribers:
                self._subscribers.remove(subscription)
            if not self._subscribers:
                await self._stop()

    async def poll(self) -> None:
        """One read, diffed and published. The poller calls this every interval; calling it directly is a poll now."""
        async with self._lock:
            for event in await self._events():
                for each in tuple(self._subscribers):
                    if not each.offer(event):
                        self._subscribers.remove(each)
            if not self._subscribers:
                self._forget()

    async def _poll_forever(self) -> None:
        while True:
            await asyncio.sleep(self._interval)
            await self.poll()

    async def _stop(self) -> None:
        poller, self._poller = self._poller, None
        if poller is not None:
            poller.cancel()
            await asyncio.gather(poller, return_exceptions=True)
        self._forget()

    def _forget(self) -> None:
        self._diff.forget()
        self._failure = None

    async def _events(self) -> list[Event]:
        try:
            value = await self._read()
        except ReadFailed as error:
            return self._failed(str(error))
        except Exception as error:  # noqa: BLE001 -- whatever a read raises is told to the listeners, the poller carries on
            return self._failed(f"{type(error).__name__}: {error}")
        recovered, self._failure = self._failure is not None, None
        events = self._diff.compare(value)
        return [Resync()] if recovered else events

    def _failed(self, text: str) -> list[Event]:
        self._diff.forget()
        if self._failure == text:
            return []
        self._failure = text
        return [Error(text)]
