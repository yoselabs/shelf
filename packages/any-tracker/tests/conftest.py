"""Fixtures: the in-memory tracker and bd over its in-memory runner."""

from __future__ import annotations

import pytest

from any_tracker.testing import FakeTracker


@pytest.fixture
def fake() -> FakeTracker:
    return FakeTracker()
