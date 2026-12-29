from __future__ import annotations

import pytest

from any_clock import Sample, Stopwatch


class Host:
    def __init__(self, now: float = 1000.0) -> None:
        self.now, self.samples, self.invalidated = now, [], 0
        self.fail_write = False

    def clock(self) -> float:
        return self.now

    def write(self, sample: Sample) -> None:
        if self.fail_write:
            message = "full"
            raise OSError(message)
        self.samples.append(sample)

    def invalidate(self) -> None:
        self.invalidated += 1

    def watch(self) -> Stopwatch:
        return Stopwatch(self.clock, self.write, self.invalidate)


def test_samples_count_elapsed_command_offset_and_seal() -> None:
    host = Host()
    watch = host.watch()
    host.now += 4
    watch.mark_command()
    host.now += 3
    watch.seal()
    host.now += 9
    watch.sample()
    assert host.samples == [Sample(0, 0.0, None, False), Sample(1, 4.0, 4.0, False), Sample(2, 7.0, 4.0, True)]
    assert not watch.running


@pytest.mark.parametrize(
    "bad",
    [
        pytest.param(-1.0, id="rest-367-0"),
        pytest.param(float("nan"), id="rest-367-1"),
    ],
)
def test_an_invalid_clock_invalidates_and_can_never_seal(bad: float) -> None:
    host = Host()
    watch = host.watch()
    host.now += 4
    watch.sample()
    host.now = 1000 + bad
    watch.sample()
    host.now = 1010
    watch.seal()
    assert host.invalidated == 1
    assert [s.sealed for s in host.samples] == [False, False]


def test_a_clock_that_raises_is_contained() -> None:
    host = Host()

    def broken() -> float:
        message = "clock unavailable"
        raise RuntimeError(message)

    watch = Stopwatch(broken, host.write, host.invalidate)
    watch.sample()
    watch.seal()
    assert (host.samples, host.invalidated) == ([], 1)


def test_a_failing_write_stops_the_stopwatch_without_raising() -> None:
    host = Host()
    watch = host.watch()
    host.fail_write = True
    host.now += 1
    watch.sample()
    host.fail_write = False
    host.now += 1
    watch.seal()
    assert [s.number for s in host.samples] == [0]
    assert host.invalidated == 0


def test_a_failing_invalidate_is_contained() -> None:
    def invalidate() -> None:
        message = "gone"
        raise OSError(message)

    Stopwatch(lambda: float("nan"), lambda s: None, invalidate)
