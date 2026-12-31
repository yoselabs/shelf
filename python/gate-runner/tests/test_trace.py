from __future__ import annotations

import json
import os
import threading
from concurrent.futures import ThreadPoolExecutor
from typing import TYPE_CHECKING

from gate_runner import trace
from gate_runner.gate_lease import hold
from gate_runner.runlog import open_run

if TYPE_CHECKING:
    from pathlib import Path

    from any_lease import Waiting

NOW = 1000.0


def _summary(**steps: dict[str, object]) -> str:
    body = {"run": "r1", "state": "running", "verdict": "running", "steps": {n: {"step": n, **i} for n, i in steps.items()}}
    return json.dumps(body)


def _passes(step: str, *seconds: int) -> list[dict[str, object]]:
    return [{"step": step, "status": "pass", "seconds": s} for s in seconds]


def test_a_step_shows_waiting_running_and_done_with_its_times() -> None:
    text = _summary(
        lint={"status": "pass", "outcome": "pass", "seconds": 10, "began": 900.0, "ran": 900.0, "ended": 910.0},
        types={"status": "running", "outcome": "unknown", "began": 950.0},
        test={"status": "running", "outcome": "unknown", "began": 950.0, "ran": 960.0},
        docs={"status": "pending", "outcome": "unknown"},
        old={"status": "skipped", "outcome": "reused", "why": "receipt abc"},
    )
    found = trace.parse(text, now=NOW)
    assert found is not None
    states = {s.name: (s.state, s.seconds) for s in found.steps}
    assert states == {
        "lint": ("pass", 10.0),
        "types": ("waiting", 0.0),
        "test": ("running", 40.0),
        "docs": ("pending", 0.0),
        "old": ("reused", 0.0),
    }


def test_parallel_steps_get_their_own_lanes_and_serial_ones_share() -> None:
    text = _summary(
        a={"status": "pass", "outcome": "pass", "began": 0.0, "ran": 0.0, "ended": 10.0},
        b={"status": "pass", "outcome": "pass", "began": 0.0, "ran": 0.0, "ended": 20.0},
        c={"status": "pass", "outcome": "pass", "began": 10.0, "ran": 12.0, "ended": 30.0, "wait": 2.0},
    )
    found = trace.parse(text, now=NOW)
    assert found is not None
    assert {s.name: s.lane for s in found.steps} == {"a": 0, "b": 1, "c": 0}
    assert found.lanes == 2
    assert found.last == "c"


def test_a_step_is_slow_against_its_usual_only_with_enough_history() -> None:
    text = _summary(
        test={"status": "running", "outcome": "unknown", "began": 700.0, "ran": 700.0},
        lint={"status": "running", "outcome": "unknown", "ran": 900.0},
    )
    rows = [*_passes("test", 100, 110, 90), *_passes("lint", 1, 1)]
    found = trace.parse(text, rows, now=NOW)
    assert found is not None
    test, lint = found.steps
    assert (test.usual, test.slow) == (trace.Usual(100.0, 3), True)
    assert (lint.usual, lint.slow) == (None, False)


def test_a_step_that_waited_for_a_slot_is_named_as_holding_the_run_up() -> None:
    text = _summary(
        test={"status": "pass", "outcome": "pass", "began": 0.0, "ran": 30.0, "ended": 60.0, "wait": 30.0},
        lint={"status": "pass", "outcome": "pass", "wait": 0.5},
    )
    found = trace.parse(text)
    assert found is not None
    assert found.held_up == ("test",)


def test_hostile_content_is_bounded_and_typed() -> None:
    steps = {f"s{i}": {"status": "pass", "why": "x\x1b[31m" + "y" * 1000, "ran": float("nan"), "wait": True} for i in range(500)}
    found = trace.parse(json.dumps({"run": "r", "steps": steps, "queue": {"holder": "not a dict", "state": 7}}))
    assert found is not None
    assert len(found.steps) == trace.MAX_STEPS
    assert all("\x1b" not in s.why and len(s.why) <= trace.TEXT and s.wait == 0.0 and s.ran is None for s in found.steps)
    assert found.queue == {"state": "", "for": "", "since": None, "holder": {"who": "", "pid": None}}
    assert trace.parse("[1]") is None
    assert trace.parse("not json") is None
    assert trace.parse(json.dumps({"steps": {"a": 1}})) is not None


def test_read_refuses_a_link_and_an_oversized_file(tmp_path: Path) -> None:
    real = tmp_path / "real.json"
    real.write_text(_summary(a={"status": "pass"}))
    (tmp_path / "summary.json").symlink_to(real)
    assert trace.read(tmp_path) is None
    (tmp_path / "summary.json").unlink()
    (tmp_path / "summary.json").write_text(" " * (trace.MAX_BYTES + 1))
    assert trace.read(tmp_path) is None
    assert trace.read(tmp_path / "missing") is None


def test_log_tail_reads_only_the_end_of_a_log_inside_the_folder(tmp_path: Path) -> None:
    (tmp_path / "lint.log").write_text("first\n" + "x" * 10_000 + "\nlast line\x1b\n")
    outside = tmp_path.parent / "secret.log"
    outside.write_text("secret")
    (tmp_path / "bad.log").symlink_to(outside)
    base = {
        "state": "fail",
        "began": None,
        "ran": None,
        "ended": None,
        "seconds": 0.0,
        "wait": 0.0,
        "why": "",
        "lane": 0,
        "usual": None,
        "slow": False,
    }
    tail = trace.log_tail(tmp_path, trace.Step(name="lint", log=str(tmp_path / "lint.log"), **base))
    assert tail.endswith("last line\n")
    assert len(tail) <= trace.TAIL
    assert trace.log_tail(tmp_path, trace.Step(name="bad", log=str(tmp_path / "bad.log"), **base)) == ""
    assert trace.log_tail(tmp_path, trace.Step(name="gone", log="", **base)) == ""


def test_the_run_log_records_times_and_a_queued_state(tmp_path: Path) -> None:
    env = {"GATE_LOG_ROOT": str(tmp_path), "GATE_LABEL": "subtask", "PATH": os.environ["PATH"]}
    run = open_run(tmp_path, env, argv=["gate"], runner="just")
    assert run is not None
    run.plan(["lint"], {}, {})
    run.mark("lint", "running")
    run.launched("lint")
    run.mark("lint", "pass", 3)
    found = trace.read(run.folder)
    assert found is not None
    step = found.steps[0]
    assert (step.state, step.began is not None, step.ended is not None, found.label) == ("pass", True, True, "subtask")


def test_a_check_waiting_for_the_gate_slot_writes_who_holds_it(tmp_path: Path) -> None:
    env = {"GATE_LOG_ROOT": str(tmp_path / "logs"), "PATH": os.environ["PATH"]}
    run = open_run(tmp_path, env, argv=["gate"], runner="just")
    assert run is not None
    queued = run.queued
    seen = threading.Event()

    def noted(wait: Waiting) -> None:
        queued(wait)
        seen.set()

    def second() -> None:
        with hold(
            tmp_path / "leases",
            slots=1,
            wait_limit=5,
            label="second",
            env={},
            say=lambda _: None,
            poll=0.02,
            on_wait=noted,
        ):
            pass

    with (
        ThreadPoolExecutor(max_workers=1) as pool,
        hold(tmp_path / "leases", slots=1, wait_limit=5, label="first in repo", env={}, say=lambda _: None),
    ):
        waiting = pool.submit(second)
        assert seen.wait(5)
        found = trace.read(run.folder)
        assert found is not None
        assert (found.state, found.verdict) == ("queued", "running")
        assert found.queue is not None
        assert found.queue["state"] == "waiting"
        assert "first in repo" in str(found.queue["holder"])
    waiting.result(timeout=5)
    run.plan(["lint"], {}, {})
    after = trace.read(run.folder)
    assert after is not None
    assert (after.state, after.queue) == ("running", None)


def test_stats_rank_steps_by_mean_and_count_failures() -> None:
    rows = [
        *_passes("test", 100, 120),
        {"step": "test", "status": "FAIL", "seconds": 140},
        *_passes("lint", 2, 4),
        {"step": "x", "status": "skipped", "seconds": 0},
        {"step": "<run>", "status": "ok", "seconds": 9},
    ]
    found = trace.stats(rows)
    assert [(s.name, s.runs, s.mean, s.p90, s.fail_rate) for s in found] == [("test", 3, 120.0, 140.0, 0.33), ("lint", 2, 3.0, 4.0, 0.0)]
    assert found[0].recent == (100.0, 120.0, 140.0)
