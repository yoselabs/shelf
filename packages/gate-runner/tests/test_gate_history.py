"""The timing history: one JSON line per step per run, kept outside the pruned run folders, and read back (shelf-kpwe)."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from typing import TYPE_CHECKING

import pytest
from gate_runner import runlog
from gate_runner.history import RUN, read, top_steps, trend
from gate_runner.runlog import KEEP_RUNS, open_run

if TYPE_CHECKING:
    from pathlib import Path


def _run(repo: Path, root: Path, number: int, seconds: dict[str, int], monkeypatch: pytest.MonkeyPatch) -> str:
    monkeypatch.setattr(runlog, "_run_id", lambda: f"20261201-0000{number:02d}-1")
    log = open_run(repo, {"GATE_LOG_ROOT": str(root)}, argv=["gate"], runner="just")
    assert log is not None
    log.plan([*seconds, "lint"], {"lint": "skipped lint: receipt abc"}, {name: f"run {name}: changed" for name in seconds})
    for name, secs in seconds.items():
        log.mark(name, "running")
        log.mark(name, "pass", secs)
    log.finish("ok")
    return log.run


def test_every_step_of_a_run_leaves_one_line_with_its_facts(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = tmp_path / "logs"
    run = _run(tmp_path, root, 1, {"test": 120}, monkeypatch)
    lines = [json.loads(line) for line in (root / "history.jsonl").read_text().splitlines()]
    by_step = {row["step"]: row for row in lines}
    assert set(by_step) == {"test", "lint", RUN}
    assert by_step[RUN]["seconds"] >= 0
    assert by_step[RUN]["ran"] == ["test"]  # the steps that ran, skipped ones left out
    test = by_step["test"]
    assert (test["run"], test["status"], test["seconds"], test["skip"]) == (run, "pass", 120, "")
    assert isinstance(test["load_start"], float)
    assert isinstance(test["load_end"], float)
    assert "sha" in test
    assert by_step["lint"]["status"] == "skipped"
    assert by_step["lint"]["skip"].endswith("receipt abc")


def test_a_pruned_run_still_leaves_its_lines(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = tmp_path / "logs"
    first = _run(tmp_path, root, 1, {"test": 100}, monkeypatch)
    for number in range(2, KEEP_RUNS + 4):
        _run(tmp_path, root, number, {"test": 100 + number}, monkeypatch)
    assert not (root / first).exists()  # the folder was pruned
    rows = read(root)
    assert first in {row["run"] for row in rows}
    assert len([r for r in rows if r["step"] == "test"]) == KEEP_RUNS + 3


def test_the_history_reads_back_the_top_steps_and_the_trend_of_one(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = tmp_path / "logs"
    for number, (test, lint) in enumerate([(100, 10), (200, 10), (300, 12)], start=1):
        _run(tmp_path, root, number, {"test": test, "lint": lint}, monkeypatch)
    rows = read(root)
    assert [(name, mean) for name, mean, _ in top_steps(rows, 2)] == [("test", 200.0), ("lint", pytest.approx(10.67, abs=0.01))]
    assert trend(rows, "test") == [100, 200, 300]  # oldest first; a skipped run is not a timing


def test_a_torn_line_is_skipped_not_fatal(tmp_path: Path) -> None:
    (tmp_path / "history.jsonl").write_text('{"step": "a", "status": "pass", "seconds": 3, "run": "r"}\n{"step": "b", "sta\n')
    assert [row["step"] for row in read(tmp_path)] == ["a"]


def test_the_history_verb_prints_the_slowest_steps_and_a_trend(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = tmp_path / "logs"
    for number, test in enumerate([100, 300], start=1):
        _run(tmp_path, root, number, {"test": test, "lint": 5}, monkeypatch)
    env = {**os.environ, "GATE_LOG_ROOT": str(root)}
    top = subprocess.run(
        [sys.executable, "-m", "gate_runner", "history", "--top", "1"], capture_output=True, text=True, check=True, env=env
    )
    assert top.stdout == "test 200s mean over 2 runs\n"
    one = subprocess.run(
        [sys.executable, "-m", "gate_runner", "history", "--step", "test"], capture_output=True, text=True, check=True, env=env
    )
    assert one.stdout == "test: 2 runs, seconds oldest first: 100 300\n"
