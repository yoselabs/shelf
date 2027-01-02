from __future__ import annotations

import json
import os
import threading
from typing import TYPE_CHECKING
from unittest.mock import Mock

import pytest
from gate_runner import run_memory
from gate_runner import steps as gate_steps
from gate_runner.execution import Execution
from gate_runner.receipts import Receipts
from gate_runner.runner import RunResult
from gate_runner.step_types import Report, Step
from gate_runner.suite_results import SuiteResults
from stream_proc.procfs import Proc

if TYPE_CHECKING:
    from pathlib import Path

    from gate_runner.step_process import StepInvocation

LIMIT = 1000
OVER = 1200


@pytest.mark.parametrize(("held", "stopped"), [(500, False), (OVER, True)])
def test_memory_verdict_withholds_passes_and_failure_retries(tmp_path: Path, held: int, *, stopped: bool) -> None:
    row = Proc(os.getpid(), 1, 1, 1, "start", "R", cmd="worker", rss=held)
    probe = run_memory.MemoryProbe(lambda: {row.pid: row}, lambda: 0.0, LIMIT)
    stop = threading.Event()
    messages: list[str] = []
    memory = run_memory.RunMemory(stop, messages.append, {"GATE_RUN_HISTORY": str(tmp_path / "machine" / "runs.jsonl")}, reading=probe)
    memory.prepare(tmp_path / "memory-stop")
    memory.sample()
    report = memory.judged(Report((Step("test", 0, 0, ""),), 0))
    receipts = Receipts(tmp_path / "receipts.json")
    results = SuiteResults({"suite"}, {"suite": ["suite::failure"]}, memory.reason)
    results.record(receipts, [("suite", "key")], RunResult(1, "rss") if stopped else RunResult(0, None), messages.append)
    assert stop.is_set() is stopped
    assert bool(report.not_judged) is stopped
    assert receipts.has("suite", "key") is not stopped
    if stopped:
        assert len(messages) == 1
        assert "held 1200 bytes" in messages[0]
        assert "limit 1000 bytes" in messages[0]
        assert "worker" in messages[0]
        assert receipts.record("suite", "key") == ()
    else:
        assert messages == []
    memory.record()
    metrics = json.loads((tmp_path / "machine" / "runs.jsonl").read_text(encoding="utf-8"))
    assert metrics["peak_tree_rss_bytes"] == held


def test_missing_process_table_warns_once(tmp_path: Path) -> None:
    probe = run_memory.MemoryProbe(lambda: None, lambda: 0.0, LIMIT)
    messages: list[str] = []
    memory = run_memory.RunMemory(threading.Event(), messages.append, {}, reading=probe)
    memory.prepare(tmp_path / "stop")
    memory.sample()
    memory.sample()
    assert len(messages) == 1
    assert "cannot be enforced" in messages[0]


def test_limit_sums_the_gate_and_every_descendant_but_excludes_other_trees(tmp_path: Path) -> None:
    root = os.getpid()
    child = root + 1
    grandchild = root + 2
    other = root + 3
    rows = {
        root: Proc(root, 1, root, root, "root", "R", rss=200),
        child: Proc(child, root, child, child, "child", "R", cmd="pytest", rss=500),
        grandchild: Proc(grandchild, child, grandchild, grandchild, "grandchild", "R", cmd="compiler", rss=500),
        other: Proc(other, 1, other, other, "other", "R", rss=OVER),
    }
    probe = run_memory.MemoryProbe(lambda: rows, lambda: 0.0, LIMIT)
    stop = threading.Event()
    messages: list[str] = []
    memory = run_memory.RunMemory(stop, messages.append, {}, reading=probe)
    memory.prepare(tmp_path / "stop")
    memory.sample()
    memory.sample()
    assert stop.is_set()
    assert memory.peak == OVER
    assert len(messages) == 1
    assert "pytest" in messages[0]
    assert "compiler" in messages[0]
    assert f"pid {other} " not in messages[0]


def test_nested_run_uses_the_live_ancestor_monitor(tmp_path: Path) -> None:
    parent_pid = 42
    rows = {
        parent_pid: Proc(parent_pid, 1, 1, 1, "parent", "R", rss=OVER),
        os.getpid(): Proc(os.getpid(), parent_pid, 1, 1, "child", "R"),
    }
    probe = run_memory.MemoryProbe(lambda: rows, lambda: 0.0, LIMIT)
    messages = Mock()
    memory = run_memory.RunMemory(
        threading.Event(), messages, {run_memory.OWNER: "42:parent", run_memory.STOP_FILE: str(tmp_path / "stop")}, reading=probe
    )
    memory.prepare(tmp_path / "unused")
    memory.sample()
    messages.assert_not_called()
    assert not memory.owns
    (tmp_path / "stop").write_text("memory limit exceeded", encoding="utf-8")
    assert memory.reason == "memory limit exceeded"


@pytest.mark.parametrize("alone", [500, OVER])
def test_parallel_memory_stop_retries_every_step_serially(tmp_path: Path, alone: int) -> None:
    started = threading.Barrier(3)
    held = [0]
    attempts: list[run_memory.RunMemory] = []
    ready = threading.Condition()
    calls: list[str] = []

    def read() -> dict[int, Proc]:
        row = Proc(os.getpid(), 1, 1, 1, "start", "R", rss=held[0])
        return {row.pid: row}

    def watch(memory: run_memory.RunMemory) -> None:
        with ready:
            attempts.append(memory)
            ready.notify_all()
        if len(attempts) == 1:
            started.wait(timeout=5)
            held[0] = OVER
            memory.sample()

    def step(call: StepInvocation) -> tuple[int, bool]:
        stop = call.stop
        assert isinstance(stop, threading.Event)
        with ready:
            assert ready.wait_for(lambda: attempts and attempts[-1].env[run_memory.STOP_FILE] == call.env[run_memory.STOP_FILE], timeout=5)
        calls.append(call.name)
        if len(attempts) == 1:
            started.wait(timeout=5)
            assert stop.wait(timeout=5)
            held[0] = 0
        else:
            held[0] = alone
            attempts[-1].sample()
        call.log.write_text("finished", encoding="utf-8")
        return (143, True) if stop.is_set() else (0, False)

    execution = Execution(step=step, memory=run_memory.MemoryProbe(read, lambda: 0.0, LIMIT), watch=watch)
    messages: list[str] = []
    ended: list[Step] = []
    halt = threading.Event()
    report = gate_steps.run_steps(
        ["lint", "test", "unchanged"],
        env={
            "GATE_RUNNER_BUSY": "0",
            "GATE_DETAIL_DIR": str(tmp_path),
            "GATE_RUNNER_UNJUDGED": str(tmp_path / "unjudged"),
        },
        skip={"unchanged": "skipped unchanged"},
        terminal=2,
        memory_say=messages.append,
        execution=execution,
        ended=ended.append,
        halt=halt,
        logs=tmp_path,
    )
    assert len(attempts) == 2
    assert calls[:2] == ["lint", "test"] or calls[:2] == ["test", "lint"]
    assert calls[2:] == (["lint", "test"] if alone < LIMIT else ["lint"])
    assert len(report.not_judged) == (0 if alone < LIMIT else 3)
    assert not report.failed
    assert {step.name: step for step in ended} == {step.name: step for step in report.steps}
    assert sum("one at a time" in message for message in messages) == 1
    if alone > LIMIT:
        assert any("lint alone exceeded" in message for message in messages)
    assert halt.is_set() is (alone > LIMIT)
    assert (tmp_path / "unjudged").exists() is (alone > LIMIT)
    metrics = json.loads((tmp_path / "memory.json").read_text(encoding="utf-8"))
    assert metrics["peak_tree_rss_bytes"] == OVER
    assert metrics["memory_serial_fallback"] is True


@pytest.mark.parametrize("cause", ["one step", "one active step", "caller", "fail-fast"])
def test_memory_never_retries_a_single_step_or_a_cancelled_run(tmp_path: Path, cause: str) -> None:
    held = [0]
    monitors: list[run_memory.RunMemory] = []
    ready = threading.Event()
    halt = threading.Event()
    calls: list[str] = []

    def read() -> dict[int, Proc]:
        row = Proc(os.getpid(), 1, 1, 1, "start", "R", rss=held[0])
        return {row.pid: row}

    def watch(memory: run_memory.RunMemory) -> None:
        monitors.append(memory)
        ready.set()

    def step(call: StepInvocation) -> tuple[int, bool]:
        assert ready.wait(timeout=5)
        calls.append(call.name)
        if cause == "caller":
            halt.set()
        held[0] = OVER
        monitors[-1].sample()
        call.log.write_text("attempt", encoding="utf-8")
        return (1, False) if cause == "fail-fast" else (143, True)

    report = gate_steps.run_steps(
        ["lint"] if cause == "one step" else ["lint", "test"],
        env={"GATE_RUNNER_BUSY": "0", "GATE_RUN_HISTORY": str(tmp_path / "runs.jsonl")},
        terminal=2,
        skip={"test": "skipped test"} if cause == "one active step" else None,
        halt=halt,
        execution=Execution(step=step, memory=run_memory.MemoryProbe(read, lambda: 0.0, LIMIT), watch=watch),
    )
    assert len(monitors) == 1
    assert calls
    assert all(calls.count(name) == 1 for name in calls)
    assert cause in {"caller", "fail-fast"} or "lint" in calls
    assert report.not_judged
    assert halt.is_set()
