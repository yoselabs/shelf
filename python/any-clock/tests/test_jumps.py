from __future__ import annotations

import pytest

from any_clock import Direction, Jump, JumpWatch


@pytest.mark.parametrize("broken", [False, True])
def test_opposing_jumps_ignore_elapsed_time_noise_and_stable_offsets(broken: bool) -> None:
    now = [1000.0, 10.0]
    records: list[Jump] = []

    def on_jump(jump: Jump) -> None:
        records.append(jump)
        if broken:
            message = "full"
            raise OSError(message)

    watch = JumpWatch(lambda: now[0], lambda: now[1], on_jump)
    for wall, mono in [(1002, 12), (1005, 14), (8207, 16), (8209, 18), (-6189, 20), (-6187, 22)]:
        now[:] = [wall, mono]
        watch.sample()
    assert [r.direction for r in records] == [Direction.FORWARD, Direction.BACKWARD]
    assert [r.difference for r in records] == [7200, -14400]
    assert [(r.wall_before, r.wall_after, r.monotonic_elapsed) for r in records] == [(1005, 8207, 2), (8209, -6189, 2)]


def test_sample_returns_the_jump_and_tolerance_is_configurable() -> None:
    now = [0.0, 0.0]
    watch = JumpWatch(lambda: now[0], lambda: now[1], lambda j: None, tolerance=5)
    now[:] = [4.0, 0.0]
    assert watch.sample() is None
    now[:] = [20.0, 0.0]
    jump = watch.sample()
    assert jump is not None
    assert jump.difference == 16.0
    with pytest.raises(ValueError, match="tolerance"):
        JumpWatch(lambda: 0.0, lambda: 0.0, lambda j: None, tolerance=-1)
