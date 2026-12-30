from __future__ import annotations

import os
from typing import TYPE_CHECKING
from unittest.mock import Mock

import pytest
from gate_runner.cpu_activity import affinity, measure

if TYPE_CHECKING:
    from pathlib import Path


@pytest.mark.parametrize("available", [True, False])
def test_affinity_uses_cpu_count_where_the_os_has_no_affinity_api(monkeypatch: pytest.MonkeyPatch, *, available: bool) -> None:
    monkeypatch.setattr(os, "cpu_count", Mock(return_value=3))
    if available:
        monkeypatch.setattr(os, "sched_getaffinity", Mock(return_value={2, 4}), raising=False)
    else:
        monkeypatch.delattr(os, "sched_getaffinity", raising=False)
    assert affinity() == (frozenset({2, 4}) if available else frozenset(range(3)))


def test_idle_affinity_cpus_ignore_stale_load_and_busy_cpus_outside_affinity(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    stat = tmp_path / "stat"
    stat.write_text("cpu0 100 0 0 100 0 0 0 0 0 0\ncpu1 100 0 0 100 0 0 0 0 0 0\n", encoding="utf-8")

    def advance(seconds: float) -> None:
        assert seconds == pytest.approx(0.5)
        stat.write_text("cpu0 100 0 0 140 60 0 0 0 0 0\ncpu1 200 0 0 100 0 0 0 0 0 0\n", encoding="utf-8")

    assert measure(tmp_path / "cache", frozenset({0}), stat, pause=advance, clock=lambda: 10.0) == 0
    stat.unlink()
    assert measure(tmp_path / "cache", frozenset({0}), stat, pause=advance, clock=lambda: 10.0) == 0


@pytest.mark.parametrize("text", ["", "cpu0 broken", "cpu0 0 0 0 0 0 0 0 0"])
def test_unusable_cpu_samples_raise_for_the_sizing_fallback(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, text: str) -> None:
    stat = tmp_path / "stat"
    stat.write_text(text, encoding="utf-8")
    with pytest.raises((OSError, ValueError)):
        measure(tmp_path / "cache", frozenset({0}), stat, pause=Mock(return_value=None), clock=lambda: 10.0)


def test_expired_measurements_are_sampled_again_without_counting_guest_time_twice(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    stat = tmp_path / "stat"
    cache = tmp_path / "cache"
    cache.write_text('{"at": 5, "cpus": [0], "busy": 0}', encoding="utf-8")
    stat.write_text("cpu0 100 0 0 100 0 0 0 0 50 0\n", encoding="utf-8")

    def advance(seconds: float) -> None:
        stat.write_text("cpu0 150 0 0 150 0 0 0 0 100 0\n", encoding="utf-8")

    assert measure(cache, frozenset({0}), stat, pause=advance, clock=lambda: 10.0) == pytest.approx(0.5)
