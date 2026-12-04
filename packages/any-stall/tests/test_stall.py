from __future__ import annotations

import pytest
from hypothesis import given
from hypothesis import strategies as st

from any_stall import Health, Mark, Reading, Stall, assess


class FakeClock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def make(window_s: float = 100.0) -> tuple[FakeClock, Stall]:
    clock = FakeClock()
    return clock, Stall(clock, window_s=window_s)


def test_advance_in_window_is_ok() -> None:
    clock, stall = make()
    clock.now += 150
    stall.stuck()
    stall.advanced()
    verdict = stall.verdict()
    assert verdict.health is Health.OK
    assert not verdict.alarming
    assert verdict.last_advance_at == clock.now


def test_young_detector_is_unknown_not_broken() -> None:
    clock, stall = make()
    clock.now += 10
    stall.stuck()
    assert stall.verdict().health is Health.UNKNOWN
    assert not stall.verdict().alarming


def test_all_idle_is_starved_and_quiet() -> None:
    clock, stall = make()
    for _ in range(3):
        clock.now += 50
        stall.idle()
    verdict = stall.verdict()
    assert verdict.health is Health.STARVED
    assert not verdict.alarming


def test_stuck_alone_is_broken() -> None:
    clock, stall = make()
    clock.now += 120
    stall.stuck()
    verdict = stall.verdict()
    assert verdict.health is Health.BROKEN
    assert verdict.alarming


def test_one_stuck_among_idle_is_broken() -> None:
    clock, stall = make()
    clock.now += 50
    stall.idle()
    clock.now += 50
    stall.stuck()
    clock.now += 10
    stall.idle()
    assert stall.verdict().health is Health.BROKEN


def test_silence_after_a_full_window_is_broken_not_starved() -> None:
    clock, stall = make()
    clock.now += 101
    assert stall.verdict().health is Health.BROKEN


def test_an_old_advance_expires_but_is_still_reported() -> None:
    clock, stall = make()
    stall.advanced()
    advanced_at = clock.now
    clock.now += 101
    stall.idle()
    verdict = stall.verdict()
    assert verdict.health is Health.STARVED
    assert verdict.last_advance_at == advanced_at
    assert verdict.advanced == 0


def test_window_edge_is_inclusive() -> None:
    verdict = assess([Reading(900.0, Mark.ADVANCED)], now=1000.0, window_s=100.0, watching_since=0.0)
    assert verdict.health is Health.OK


@pytest.mark.parametrize("window_s", [0.0, -1.0, float("nan"), float("inf")])
def test_bad_window_is_refused(window_s: float) -> None:
    with pytest.raises(ValueError, match="window_s"):
        Stall(FakeClock(), window_s=window_s)
    with pytest.raises(ValueError, match="window_s"):
        assess([], now=0.0, window_s=window_s, watching_since=0.0)


_readings = st.lists(st.builds(Reading, at=st.floats(0, 1000), mark=st.sampled_from(Mark)), max_size=30)


@given(readings=_readings, window_s=st.floats(1, 500))
def test_property_progress_decides_and_idle_never_alarms(readings: list[Reading], window_s: float) -> None:
    now = 1000.0
    verdict = assess(readings, now=now, window_s=window_s, watching_since=0.0)
    inside = [r for r in readings if now - window_s <= r.at <= now]
    marks = {r.mark for r in inside}
    if Mark.ADVANCED in marks:
        assert verdict.health is Health.OK
    elif Mark.STUCK in marks or not inside:
        assert verdict.health is Health.BROKEN
    else:
        assert verdict.health is Health.STARVED
    assert verdict.advanced + verdict.idle + verdict.stuck == len(inside)
    assert verdict.alarming == (verdict.health is Health.BROKEN)
