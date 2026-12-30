from __future__ import annotations

import threading
from typing import TYPE_CHECKING
from unittest.mock import Mock

import pytest
from gate_runner.steps import run_steps

if TYPE_CHECKING:
    from pathlib import Path


def test_steps_keep_the_start_activity_when_siblings_become_busy(tmp_path: Path) -> None:
    runner = tmp_path / "runner"
    runner.write_text('#!/bin/sh\nprintf "%s" "$GATE_RUNNER_BUSY"\n')
    runner.chmod(0o755)
    busy = 2.5
    samples: list[float] = []
    sampling: list[Path] = []
    sibling = threading.Event()

    def activity(cache: Path) -> float:
        samples.append(busy)
        sampling.append(cache)
        assert not cache.exists()
        return busy

    def started(name: str) -> None:
        nonlocal busy
        if name == "types":
            busy = 13.0
            sibling.set()
        else:
            assert sibling.wait(5)

    report = run_steps(["types", "test"], env={}, runner=str(runner), activity=activity, started=started)
    assert not report.failed
    assert [step.log for step in report.steps] == ["2.5", "2.5"]
    assert samples == [2.5]
    second = run_steps(["test"], env={}, runner=str(runner), activity=activity)
    assert second.steps[0].log == "13.0"
    assert sampling[0] != sampling[1]


@pytest.mark.parametrize("inherited", ["0", "2.5", "invalid", ""])
def test_nested_gates_preserve_the_outer_activity_without_sampling(tmp_path: Path, inherited: str) -> None:
    runner = tmp_path / "runner"
    runner.write_text('#!/bin/sh\nprintf "%s" "$GATE_RUNNER_BUSY"\n')
    runner.chmod(0o755)
    activity = Mock(side_effect=AssertionError("nested gate sampled again"))
    report = run_steps(["test"], env={"GATE_RUNNER_BUSY": inherited}, runner=str(runner), activity=activity)
    assert not report.failed
    assert report.steps[0].log == inherited
    activity.assert_not_called()


@pytest.mark.parametrize("failure", [OSError("no counters"), ValueError("bad counters")])
def test_failed_start_sampling_leaves_steps_to_measure_live(tmp_path: Path, failure: Exception) -> None:
    runner = tmp_path / "runner"
    runner.write_text('#!/bin/sh\nprintf "%s" "${GATE_RUNNER_BUSY-absent}"\n')
    runner.chmod(0o755)
    said: list[str] = []
    report = run_steps(["test"], env={}, runner=str(runner), activity=Mock(side_effect=failure), progress=said.append)
    assert not report.failed
    assert report.steps[0].log == "absent"
    assert any("measuring live" in line and str(failure) in line for line in said)
