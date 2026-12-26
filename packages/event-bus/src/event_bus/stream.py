from __future__ import annotations

import asyncio
import contextlib
from collections import Counter
from dataclasses import dataclass
from typing import TYPE_CHECKING, Generic, Protocol, TypeAlias, TypeVar

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator, AsyncIterator, Awaitable, Callable, Hashable, Iterable, Mapping

_T = TypeVar("_T")
_T_contra = TypeVar("_T_contra", contravariant=True)
_A = TypeVar("_A")
_B = TypeVar("_B")
_K = TypeVar("_K", bound="Hashable")
_V = TypeVar("_V")


class _Closed:
    pass


_CLOSED = _Closed()


@dataclass(frozen=True)
class Upsert:
    key: Hashable
    value: object


@dataclass(frozen=True)
class Gone:
    key: Hashable


@dataclass(frozen=True)
class Row:
    row: Hashable


@dataclass(frozen=True)
class Error:
    text: str


@dataclass(frozen=True)
class Resync:
    pass


Event: TypeAlias = Upsert | Gone | Row | Error | Resync


class EventBusError(Exception):
    pass


class ReadFailedError(EventBusError):
    pass


class TooManySubscribersError(EventBusError):
    pass


class Differ(Protocol[_T_contra]):
    def compare(self, value: _T_contra) -> list[Event]: ...

    def forget(self) -> None: ...


class Keyed(Generic[_K, _V]):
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


class Together(Generic[_A, _B]):
    def __init__(self, first: Differ[_A], second: Differ[_B]) -> None:
        self._first, self._second = first, second

    def compare(self, value: tuple[_A, _B]) -> list[Event]:
        return [*self._first.compare(value[0]), *self._second.compare(value[1])]

    def forget(self) -> None:
        self._first.forget()
        self._second.forget()


class Subscription:
    def __init__(self, depth: int) -> None:
        self._queue: asyncio.Queue[Event | _Closed] = asyncio.Queue(depth)
        self.dropped = False

    def offer(self, event: Event) -> bool:
        if self._queue.full():
            self._drop()
            return False
        self._queue.put_nowait(event)
        return True

    def _drop(self) -> None:
        self.dropped = True
        while not self._queue.empty():
            self._queue.get_nowait()
        self._queue.put_nowait(_CLOSED)

    async def get(self) -> Event | None:
        item = await self._queue.get()
        if isinstance(item, _Closed):
            self._queue.put_nowait(item)
            return None
        return item

    async def __aiter__(self) -> AsyncIterator[Event]:
        while (event := await self.get()) is not None:
            yield event


class Snapshots(Generic[_T]):
    def __init__(
        self, read: Callable[[], Awaitable[_T]], diff: Differ[_T], *, interval: float = 2.0, max_subscribers: int = 16, depth: int = 256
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
        if len(self._subscribers) >= self._max:
            message = f"{self._max} subscribers already listen"
            raise TooManySubscribersError(message)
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
        except ReadFailedError as error:
            return self._failed(str(error))
        except Exception as error:  # noqa: BLE001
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
