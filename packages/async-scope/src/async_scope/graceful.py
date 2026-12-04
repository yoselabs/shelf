"""Stop a long-running process on a signal: Ctrl-C asks, SIGTERM and SIGHUP insist.

Separate from the package root because it needs anyio (``async-scope[graceful]``).

``async with graceful_stop(say=print) as stop:`` watches this process's signals for the
body's life and puts the previous dispositions back after it:

* The first SIGINT sets ``stop.requested`` (an :class:`anyio.Event`), says :data:`NOTICE` once
  and hands SIGINT back to its previous handler, so the second press is the ordinary
  ``KeyboardInterrupt``: the abrupt stop.
* A process started with SIGINT ignored (``nohup``, ``&``, an agent's background shell) keeps it
  ignored; :data:`IGNORED` is said once and ``stop.requested`` is never set by it.
* SIGTERM and SIGHUP are the abrupt stop: the body is cancelled (its ``finally`` blocks run) and the
  block then raises ``KeyboardInterrupt``. A SIGHUP that was ignored on entry (``nohup``) stays ignored.

This process only: it sends no signal and controls no other process. Main thread only (the event
loop installs the handlers), and POSIX only.
"""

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
    """What the body holds: ``requested`` is set by the first Ctrl-C; ``ignored`` says SIGINT was off on entry."""

    def __init__(self, *, ignored: bool) -> None:
        self.requested = anyio.Event()
        self.ignored = ignored
        self._terminated = False

    @property
    def terminated(self) -> bool:
        """SIGTERM or SIGHUP arrived: the body was cancelled and the block will raise ``KeyboardInterrupt``."""
        return self._terminated


@contextlib.asynccontextmanager
async def graceful_stop(say: Callable[[str], object]) -> AsyncGenerator[GracefulStop]:
    """Watch SIGINT, SIGTERM and SIGHUP for the body; see the module docstring. Signals are watched before the body runs."""
    found = signal.getsignal(signal.SIGINT)
    previous = signal.default_int_handler if found is None else found  # Python cannot always name it
    sigint_ignored = previous == signal.SIG_IGN
    stop = GracefulStop(ignored=sigint_ignored)
    abrupt = [signal.SIGTERM]
    if signal.getsignal(signal.SIGHUP) != signal.SIG_IGN:  # `nohup` ignores it: that stays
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
    _restore(signal.SIGINT, previous)  # the event loop puts back Python's default, not what was there
    if stop.terminated:
        raise KeyboardInterrupt


def _restore(number: signal.Signals, handler: _Handler) -> None:
    signal.signal(number, handler)


async def _watch_first_press(
    stop: GracefulStop, say: Callable[[str], object], previous: _Handler, *, task_status: TaskStatus[None]
) -> None:
    """The first SIGINT: the flag, the notice once, and the receiver closed so the previous handler is back for the second."""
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
    """SIGTERM or SIGHUP: cancel the whole block; ``graceful_stop`` raises ``KeyboardInterrupt`` once it has unwound."""
    with anyio.open_signal_receiver(*numbers) as signals:
        task_status.started()
        async for _ in signals:
            break
    stop._terminated = True  # noqa: SLF001 — the watcher is this class's own mechanism
    group.cancel_scope.cancel()


__all__ = ["IGNORED", "NOTICE", "GracefulStop", "graceful_stop"]
