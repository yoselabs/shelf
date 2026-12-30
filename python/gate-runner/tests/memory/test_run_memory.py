from __future__ import annotations

import json
import os
import threading
from typing import TYPE_CHECKING
from unittest.mock import Mock

import pytest
from gate_runner import run_memory
from gate_runner import steps as gate_steps
from gate_runner.receipts import Receipts
from gate_runner.runner import RunResult
from gate_runner.step_types import Report, Step
from gate_runner.suite_results import SuiteResults
from stream_proc.procfs import Proc

if TYPE_CHECKING:
    from pathlib import Path

LIMIT = 1000
OVER = 1200


@pytest.mark.parametrize(("held", "stopped"), [(500, False), (OVER, True)])
def test_memory_verdict_withholds_passes_and_failure_retries(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, held: int, *, stopped: bool
) -> None:
    row = Proc(os.getpid(), 1, 1, 1, "start", "R", cmd="worker", rss=held)
    probe = run_memory.MemoryProbe(lambda: {row.pid: row}, lambda: 0.0, LIMIT)
    monkeypatch.setattr(run_memory, "probe", lambda: probe)
    stop = threading.Event()
    messages: list[str] = []
    memory = run_memory.RunMemory(stop, messages.append, {"GATE_RUN_HISTORY": str(tmp_path / "machine" / "runs.jsonl")})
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


def test_missing_process_table_warns_once(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(run_memory, "probe", lambda: run_memory.MemoryProbe(lambda: None, lambda: 0.0, LIMIT))
    messages: list[str] = []
    memory = run_memory.RunMemory(threading.Event(), messages.append, {})
    memory.prepare(tmp_path / "stop")
    memory.sample()
    memory.sample()
    assert len(messages) == 1
    assert "cannot be enforced" in messages[0]


def test_limit_sums_the_gate_and_every_descendant_but_excludes_other_trees(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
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
    monkeypatch.setattr(run_memory, "probe", lambda: run_memory.MemoryProbe(lambda: rows, lambda: 0.0, LIMIT))
    stop = threading.Event()
    messages: list[str] = []
    memory = run_memory.RunMemory(stop, messages.append, {})
    memory.prepare(tmp_path / "stop")
    memory.sample()
    memory.sample()
    assert stop.is_set()
    assert memory.peak == OVER
    assert len(messages) == 1
    assert "pytest" in messages[0]
    assert "compiler" in messages[0]
    assert f"pid {other} " not in messages[0]


def test_nested_run_uses_the_live_ancestor_monitor(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    parent_pid = 42
    rows = {
        parent_pid: Proc(parent_pid, 1, 1, 1, "parent", "R", rss=OVER),
        os.getpid(): Proc(os.getpid(), parent_pid, 1, 1, "child", "R"),
    }
    monkeypatch.setattr(run_memory, "probe", lambda: run_memory.MemoryProbe(lambda: rows, lambda: 0.0, LIMIT))
    messages = Mock()
    memory = run_memory.RunMemory(
        threading.Event(), messages, {run_memory.OWNER: "42:parent", run_memory.STOP_FILE: str(tmp_path / "stop")}
    )
    memory.prepare(tmp_path / "unused")
    memory.sample()
    messages.assert_not_called()
    assert not memory.owns
    (tmp_path / "stop").write_text("memory limit exceeded", encoding="utf-8")
    assert memory.reason == "memory limit exceeded"


def test_one_limit_cancels_parallel_steps_while_they_are_running(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    started = threading.Barrier(3)
    held = [0]

    def read() -> dict[int, Proc]:
        row = Proc(os.getpid(), 1, 1, 1, "start", "R", rss=held[0])
        return {row.pid: row}

    def watch(memory: run_memory.RunMemory) -> None:
        started.wait(timeout=5)
        held[0] = OVER
        memory.sample()

    def step(name: str, log: Path, **kwargs: object) -> tuple[int, bool]:
        stop = kwargs["stop"]
        assert isinstance(stop, threading.Event)
        started.wait(timeout=5)
        assert stop.wait(timeout=5)
        log.write_text("interrupted", encoding="utf-8")
        return 143, True

    monkeypatch.setattr(run_memory, "probe", lambda: run_memory.MemoryProbe(read, lambda: 0.0, LIMIT))
    monkeypatch.setattr(run_memory.RunMemory, "_watch", watch)
    monkeypatch.setattr(gate_steps, "_run_step", step)
    messages: list[str] = []
    report = gate_steps.run_steps(
        ["lint", "test"],
        env={"GATE_RUNNER_BUSY": "0", "GATE_RUN_HISTORY": str(tmp_path / "runs.jsonl")},
        terminal=2,
        memory_say=messages.append,
    )
    assert len(report.not_judged) == 2
    assert not report.failed
    assert len(messages) == 1
