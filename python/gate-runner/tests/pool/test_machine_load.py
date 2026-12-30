from __future__ import annotations

import pytest
from gate_runner.machine_load import QuietMachine, overloaded


@pytest.mark.parametrize(("busy", "cores", "expected"), [(0.5, 1, False), (0.51, 1, True), (4.0, 8, False), (4.1, 8, True)])
def test_overload_reserves_half_the_available_cores(busy: float, cores: int, *, expected: bool) -> None:
    assert overloaded(busy, cores) is expected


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
