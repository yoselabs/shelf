from __future__ import annotations

import contextlib
import signal
from typing import TYPE_CHECKING, Final

import anyio

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator, Callable
    from types import FrameType

    from anyio.abc import TaskGroup, TaskStatus

    _Handler = Callable[[int, FrameType | None], object] | int | signal.Handlers

NOTICE: Final = "Stopping after the current move; Ctrl-C again to exit at once."
IGNORED: Final = "Ctrl-C is ignored in this process (started with SIGINT ignored); only SIGTERM stops it, abruptly."


class GracefulStop:
    def __init__(self, *, ignored: bool) -> None:
        self.requested = anyio.Event()
        self.ignored = ignored
        self._terminated = False

    @property
    def terminated(self) -> bool:
        return self._terminated


@contextlib.asynccontextmanager
async def graceful_stop(say: Callable[[str], object]) -> AsyncGenerator[GracefulStop]:
    found = signal.getsignal(signal.SIGINT)
    previous = signal.default_int_handler if found is None else found
    sigint_ignored = previous == signal.SIG_IGN
    stop = GracefulStop(ignored=sigint_ignored)
    abrupt = [signal.SIGTERM]
    if signal.getsignal(signal.SIGHUP) != signal.SIG_IGN:
        abrupt.append(signal.SIGHUP)
    async with anyio.create_task_group() as group:
        await group.start(_watch_abrupt, group, stop, tuple(abrupt))
        if sigint_ignored:
            say(IGNORED)
        else:
            await group.start(_watch_first_press, stop, say, previous)
        try:
            yield stop
        finally:
            group.cancel_scope.cancel()
    _restore(signal.SIGINT, previous)
    if stop.terminated:
        raise KeyboardInterrupt


def _restore(number: signal.Signals, handler: _Handler) -> None:
    signal.signal(number, handler)


async def _watch_first_press(
    stop: GracefulStop, say: Callable[[str], object], previous: _Handler, *, task_status: TaskStatus[None]
) -> None:
    with anyio.open_signal_receiver(signal.SIGINT) as signals:
        task_status.started()
        async for _ in signals:
            break
    _restore(signal.SIGINT, previous)
    stop.requested.set()
    say(NOTICE)


async def _watch_abrupt(
    group: TaskGroup, stop: GracefulStop, numbers: tuple[signal.Signals, ...], *, task_status: TaskStatus[None]
) -> None:
    with anyio.open_signal_receiver(*numbers) as signals:
        task_status.started()
        async for _ in signals:
            break
    stop._terminated = True  # noqa: SLF001
    group.cancel_scope.cancel()


__all__ = ["IGNORED", "NOTICE", "GracefulStop", "graceful_stop"]
