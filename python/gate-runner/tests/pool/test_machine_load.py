from __future__ import annotations

import pytest
from gate_runner.cpu_activity import CpuActivity
from gate_runner.machine_load import QuietMachine, overloaded
from hypothesis import given, settings
from hypothesis import strategies as st


@pytest.mark.parametrize(("busy", "own", "expected"), [(30.0, 0.0, True), (30.0, 20.0, False), (20.0, 0.0, False)])
def test_the_whole_rerun_counts_middle_load_and_excludes_its_own_cpu(busy: float, own: float, *, expected: bool) -> None:
    readings = iter([CpuActivity(100, 10, 5, 4), CpuActivity(100 + busy, 20, 5 + own, 4)])
    machine = QuietMachine(probe=lambda: False, read=readings.__next__)
    messages: list[str] = []
    start = machine.begin(messages.append)
    assert machine.finish(start, messages.append) is expected
    assert not messages


@pytest.mark.parametrize("failed", [0, 1])
def test_a_failed_window_reading_judges_the_limit_as_usual(failed: int) -> None:
    calls = [0]

    def read() -> CpuActivity:
        calls[0] += 1
        if calls[0] == failed + 1:
            message = "counters unavailable"
            raise OSError(message)
        return CpuActivity(0, float(calls[0]), 0, 4)

    machine = QuietMachine(probe=lambda: False, read=read)
    messages: list[str] = []
    assert machine.finish(machine.begin(messages.append), messages.append) is None
    assert any("judging CPU limit as usual" in message for message in messages)


@pytest.mark.parametrize(("busy", "cores", "expected"), [(0.5, 1, False), (0.51, 1, True), (4.0, 8, False), (4.1, 8, True)])
def test_overload_reserves_half_the_available_cores(busy: float, cores: int, *, expected: bool) -> None:
    assert overloaded(busy, cores) is expected


@settings(derandomize=True, max_examples=50)
@given(st.floats(min_value=0, allow_infinity=False), st.floats(min_value=0, allow_infinity=False), st.integers(1, 2**31))
def test_overloaded_is_monotone_in_load_and_reserves_exactly_half(first: float, second: float, cores: int) -> None:
    low, high = sorted((first, second))
    assert not overloaded(low, cores) or overloaded(high, cores)
    assert not overloaded(cores / 2, cores)
    assert overloaded(float(cores), cores)


@settings(derandomize=True, max_examples=30)
@given(st.one_of(st.floats(max_value=-1), st.sampled_from([float("nan"), float("inf")])), st.integers(min_value=1))
def test_overloaded_refuses_invalid_measurements(busy: float, cores: int) -> None:
    with pytest.raises(ValueError, match="invalid machine load"):
        overloaded(busy, cores)


@settings(derandomize=True, max_examples=30)
@given(st.floats(min_value=0, allow_infinity=False), st.integers(max_value=0))
def test_overloaded_refuses_zero_or_negative_core_counts(busy: float, cores: int) -> None:
    with pytest.raises(ValueError, match="invalid machine load"):
        overloaded(busy, cores)


@pytest.mark.parametrize(("readings", "expected", "waits"), [([True, False], False, 1), ([True] * 17, True, 15), ([False], False, 0)])
def test_wait_for_quiet_is_bounded(readings: list[bool], *, expected: bool, waits: int) -> None:
    samples = iter(readings)
    elapsed = [0.0]
    pauses: list[float] = []

    def pause(seconds: float) -> None:
        pauses.append(seconds)
        elapsed[0] += seconds

    machine = QuietMachine(lambda: next(samples), pause, lambda: elapsed[0])
    assert machine.wait(lambda _message: None) is expected
    assert len(pauses) == waits
    assert elapsed[0] <= 30


def test_measurement_failure_is_reported_and_judged_strictly() -> None:
    def unavailable() -> bool:
        message = "probe unavailable"
        raise OSError(message)

    messages: list[str] = []
    machine = QuietMachine(unavailable, lambda _seconds: None, lambda: 0.0)
    assert machine.wait(messages.append) is None
    assert "judging CPU limit as usual" in messages[0]
