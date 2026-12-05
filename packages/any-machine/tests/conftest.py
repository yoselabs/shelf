"""A manual clock and an any-work table on a temp dir whose policy quarantines the third transient failure."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from any_work import Exponential, Work
from any_work.testing import ManualClock

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path


@pytest.fixture
def clock() -> ManualClock:
    return ManualClock()


@pytest.fixture
def work(tmp_path: Path, clock: ManualClock) -> Iterator[Work]:
    table = Work(tmp_path / "work.db", tmp_path / "leases", clock=clock, retry=Exponential(max_attempts=3, base=10.0, cap=100.0))
    yield table
    table.close()
