from __future__ import annotations

import asyncio
import inspect
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable, Sequence


def raise_failures(errors: Sequence[BaseException]) -> None:
    if len(errors) == 1:
        raise errors[0]
    if errors:
        msg = "cleanup failed"
        raise BaseExceptionGroup(msg, list(errors))


def cleanup_sync(*steps: Callable[[], object]) -> None:
    errors: list[BaseException] = []
    for step in steps:
        try:
            step()
        except BaseException as exc:  # noqa: BLE001
            errors.append(exc)
    raise_failures(errors)


async def cleanup(*steps: Callable[[], Awaitable[object] | object], within: float) -> None:
    errors: list[BaseException] = []
    for step in steps:
        try:
            await _bounded(step, within)
        except BaseException as exc:  # noqa: BLE001
            errors.append(exc)
    raise_failures(errors)


async def _call(step: Callable[[], Awaitable[object] | object]) -> None:
    result = step()
    if inspect.isawaitable(result):
        await result


def _consume(task: asyncio.Task[None]) -> None:
    if not task.cancelled():
        task.exception()


async def _bounded(step: Callable[[], Awaitable[object] | object], within: float) -> None:
    task = asyncio.ensure_future(_call(step))
    task.add_done_callback(_consume)
    try:
        async with asyncio.timeout(within):
            await asyncio.shield(task)
    except asyncio.CancelledError as cancel:
        await asyncio.wait({task}, timeout=within)
        task.cancel()
        failure = task.exception() if task.done() and not task.cancelled() else None
        if failure is not None:
            msg = "cleanup failed"
            raise BaseExceptionGroup(msg, [cancel, failure]) from None
        raise
    except TimeoutError:
        task.cancel()
        raise
