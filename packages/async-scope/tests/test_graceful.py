"""Real signals sent to this process while the loop runs: the receiver owns them, so nothing reaches pytest."""

from __future__ import annotations

import os
import signal

import anyio
import pytest
from anyio.lowlevel import checkpoint
from async_scope.graceful import IGNORED, NOTICE, graceful_stop

pytestmark = pytest.mark.asyncio


def _send(number: signal.Signals) -> None:
    os.kill(os.getpid(), number)


async def test_the_first_ctrl_c_sets_the_flag_and_says_the_notice_once() -> None:
    said: list[str] = []
    async with graceful_stop(said.append) as stop:
        assert not stop.requested.is_set()
        _send(signal.SIGINT)
        with anyio.fail_after(5):
            await stop.requested.wait()
    assert said == [NOTICE]
    assert not stop.terminated


async def test_the_previous_sigint_handler_is_back_after_the_first_press() -> None:
    before = signal.getsignal(signal.SIGINT)
    async with graceful_stop(lambda _: None) as stop:
        _send(signal.SIGINT)
        with anyio.fail_after(5):
            await stop.requested.wait()
        await checkpoint()
        # the second press is the ordinary abrupt stop: not ours any more
        assert signal.getsignal(signal.SIGINT) == before
    assert signal.getsignal(signal.SIGINT) == before


async def test_sigterm_cancels_the_body_runs_its_cleanup_then_raises_keyboard_interrupt() -> None:
    cleaned: list[str] = []
    with pytest.raises(KeyboardInterrupt):
        async with graceful_stop(lambda _: None) as stop:
            try:
                _send(signal.SIGTERM)
                await anyio.sleep_forever()
            finally:
                cleaned.append("done")
    assert cleaned == ["done"]
    assert stop.terminated
    assert not stop.requested.is_set()


async def test_sighup_is_the_abrupt_stop_too() -> None:
    with pytest.raises(KeyboardInterrupt):
        async with graceful_stop(lambda _: None):
            _send(signal.SIGHUP)
            await anyio.sleep_forever()


async def test_an_ignored_sigint_stays_ignored_and_is_said_once() -> None:
    said: list[str] = []
    previous = signal.signal(signal.SIGINT, signal.SIG_IGN)
    try:
        async with graceful_stop(said.append) as stop:
            assert stop.ignored
            _send(signal.SIGINT)  # ignored: nothing happens
            await checkpoint()
            assert not stop.requested.is_set()
        assert signal.getsignal(signal.SIGINT) == signal.SIG_IGN
    finally:
        signal.signal(signal.SIGINT, previous)
    assert said == [IGNORED]


async def test_an_ignored_sighup_stays_ignored() -> None:
    previous = signal.signal(signal.SIGHUP, signal.SIG_IGN)
    try:
        async with graceful_stop(lambda _: None) as stop:
            _send(signal.SIGHUP)
            await checkpoint()
            assert not stop.terminated
        assert signal.getsignal(signal.SIGHUP) == signal.SIG_IGN
    finally:
        signal.signal(signal.SIGHUP, previous)


async def test_a_body_that_finishes_leaves_the_dispositions_as_found() -> None:
    before = {n: signal.getsignal(n) for n in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP)}
    async with graceful_stop(lambda _: None):
        pass
    assert {n: signal.getsignal(n) for n in before} == before
