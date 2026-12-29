from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable, Coroutine
from typing import TYPE_CHECKING, Protocol, Self, TypeVar, cast

from async_scope.cleanup import cleanup, cleanup_sync, raise_failures

if TYPE_CHECKING:
    from types import TracebackType

_T = TypeVar("_T")

Lazy = Callable[[], Awaitable[_T]]

__all__ = ["Lazy", "ResourceScope", "cleanup", "cleanup_sync", "lazy", "memoized", "to_thread_joined"]


class _Entry(Protocol):
    async def __aexit__(self, exc_type: object, exc: object, tb: object, /) -> object: ...


class ResourceScope:
    def __init__(self) -> None:
        self._entered: list[_Entry] = []
        self._closed = False

    async def enter[T](self, resource: T) -> T:
        aenter = getattr(resource, "__aenter__", None)
        if aenter is None:
            return resource
        entered = await aenter()
        self._entered.append(cast("_Entry", resource))
        return entered  # type: ignore[no-any-return]

    def spawn[T](self, coro: Coroutine[None, None, T]) -> asyncio.Task[T]:
        if self._closed:
            coro.close()
            msg = "spawn on a closed ResourceScope"
            raise RuntimeError(msg)
        task = asyncio.ensure_future(coro)
        self._entered.append(_Spawned(task))
        return task

    async def aclose(self) -> None:
        if self._closed:
            return
        self._closed = True
        errors: list[BaseException] = []
        while self._entered:
            resource = self._entered.pop()
            try:
                await resource.__aexit__(None, None, None)
            except BaseException as exc:  # noqa: BLE001
                errors.append(exc)
        raise_failures(errors)

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        await self.aclose()


class _Spawned:
    def __init__(self, task: asyncio.Task[object]) -> None:
        self._task = task

    async def __aexit__(self, *_: object) -> None:
        self._task.cancel()
        await asyncio.wait([self._task])
        if not self._task.cancelled() and (exc := self._task.exception()) is not None:
            raise exc


def lazy[T](value: T) -> Lazy[T]:

    async def _thunk() -> T:
        return value

    return _thunk


def memoized[T](factory: Callable[[], Awaitable[T]]) -> Lazy[T]:
    lock = asyncio.Lock()
    slot: list[T] = []

    async def _thunk() -> T:
        if slot:
            return slot[0]
        async with lock:
            if not slot:
                slot.append(await factory())
        return slot[0]

    return _thunk


async def to_thread_joined[T](fn: Callable[[], T]) -> T:
    work = asyncio.ensure_future(asyncio.to_thread(fn))
    try:
        return await asyncio.shield(work)
    except asyncio.CancelledError as cancel:
        try:
            await work
        except BaseException as failure:  # noqa: BLE001
            raise_failures([cancel, failure])
        raise
