from __future__ import annotations

import asyncio
import tempfile
from pathlib import Path

from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st
from sqlite_resource import SqliteResource

_IO_SETTINGS = settings(max_examples=25, deadline=None, suppress_health_check=[HealthCheck.too_slow])


@given(n=st.integers(min_value=1, max_value=20))
@_IO_SETTINGS
def test_property_on_open_runs_exactly_once_under_any_concurrency(n: int) -> None:
    calls = 0

    async def on_open(_conn: object) -> None:
        nonlocal calls
        calls += 1

    async def run() -> None:
        with tempfile.TemporaryDirectory() as tmp:
            res = SqliteResource(Path(tmp) / "d.sqlite", on_open=on_open)
            conns = await asyncio.gather(*(res.ensure() for _ in range(n)))
            assert all(c is conns[0] for c in conns)
            await res.close()

    asyncio.run(run())
    assert calls == 1


@given(n_closes=st.integers(min_value=1, max_value=10))
@_IO_SETTINGS
def test_property_close_is_idempotent_for_any_number_of_calls(n_closes: int) -> None:

    async def run() -> None:
        with tempfile.TemporaryDirectory() as tmp:
            res = SqliteResource(Path(tmp) / "d.sqlite")
            await res.ensure()
            for _ in range(n_closes):
                await res.close()

    asyncio.run(run())


@given(n_ensures=st.integers(min_value=1, max_value=10))
@_IO_SETTINGS
def test_property_ensure_always_returns_the_same_connection(n_ensures: int) -> None:

    async def run() -> None:
        with tempfile.TemporaryDirectory() as tmp:
            res = SqliteResource(Path(tmp) / "d.sqlite")
            conns = [await res.ensure() for _ in range(n_ensures)]
            assert all(c is conns[0] for c in conns)
            await res.close()

    asyncio.run(run())
