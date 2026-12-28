from __future__ import annotations

import json
import os
import subprocess
import sys
from typing import TYPE_CHECKING, Protocol

import pytest
from gate_runner import runlog
from gate_runner.history import RUN, read, top_steps, trend
from gate_runner.runlog import KEEP_RUNS, RunLog, open_run

if TYPE_CHECKING:
    from pathlib import Path


class Git(Protocol):
    root: Path

    def git(self, *args: str) -> str: ...

    def write(self, rel: str, text: str) -> None: ...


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
    assert by_step[RUN]["ran"] == ["test"]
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
    assert not (root / first).exists()
    rows = read(root)
    assert first in {row["run"] for row in rows}
    assert len([r for r in rows if r["step"] == "test"]) == KEEP_RUNS + 3


def test_the_history_reads_back_the_top_steps_and_the_trend_of_one(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = tmp_path / "logs"
    for number, (test, lint) in enumerate([(100, 10), (200, 10), (300, 12)], start=1):
        _run(tmp_path, root, number, {"test": test, "lint": lint}, monkeypatch)
    rows = read(root)
    assert [(name, mean) for name, mean, _ in top_steps(rows, 2)] == [("test", 200.0), ("lint", pytest.approx(10.67, abs=0.01))]
    assert trend(rows, "test") == [100, 200, 300]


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


def _opened(repo: Git, tmp_path: Path) -> RunLog:
    log = open_run(repo.root, {"GATE_LOG_ROOT": str(tmp_path / "logs"), "PATH": os.environ["PATH"]}, argv=["gate"], runner="just")
    assert log is not None
    return log


def _summary(tmp_path: Path) -> dict[str, object]:
    body: dict[str, object] = json.loads((tmp_path / "logs" / "summary.json").read_text())
    return body


def _step_words(tmp_path: Path, key: str) -> dict[str, str]:
    steps = json.loads((tmp_path / "logs" / "summary.json").read_text())["steps"]
    return {name: str(info[key]) for name, info in steps.items()}


def _finished(
    log: RunLog, names: list[str], *, reused: tuple[str, ...] = (), results: dict[str, str] | None = None, state: str = "ok"
) -> None:
    log.plan(names, {n: f"skipped {n}: receipt abc" for n in reused}, {})
    for name, status in (results or {}).items():
        log.mark(name, "running")
        log.mark(name, status, 3)
    log.finish(state)


def test_the_summary_says_its_schema_and_what_it_is_about(repo: Git, tmp_path: Path) -> None:
    log = _opened(repo, tmp_path)
    _finished(log, ["lint"], results={"lint": "pass"})
    body = _summary(tmp_path)
    assert body["schema"] == 2
    assert body["commit"] == repo.git("rev-parse", "HEAD")
    assert body["tree"] == repo.git("rev-parse", "HEAD^{tree}")


def test_a_tree_the_gate_did_not_examine_says_so_instead_of_claiming_clean(repo: Git, tmp_path: Path) -> None:
    log = _opened(repo, tmp_path)
    _finished(log, ["lint"], results={"lint": "pass"})
    assert _summary(tmp_path)["dirty"] is None


def test_the_tree_the_gate_noted_is_the_tree_the_verdict_is_about(repo: Git, tmp_path: Path) -> None:
    log = _opened(repo, tmp_path)
    log.judged("abc123 base456")
    _finished(log, ["lint"], results={"lint": "pass"})
    body = _summary(tmp_path)
    assert (body["tree"], body["dirty"]) == ("abc123", True)


def test_a_noted_tree_equal_to_heads_is_clean(repo: Git, tmp_path: Path) -> None:
    log = _opened(repo, tmp_path)
    log.judged(f"{repo.git('rev-parse', 'HEAD^{tree}')} base456")
    _finished(log, ["lint"], results={"lint": "pass"})
    assert _summary(tmp_path)["dirty"] is False


def test_a_summary_outside_git_still_writes_with_empty_commit_and_tree(tmp_path: Path) -> None:
    log = open_run(tmp_path / "plain", {"GATE_LOG_ROOT": str(tmp_path / "logs")}, argv=["gate"], runner="just")
    assert log is not None
    _finished(log, ["lint"], results={"lint": "pass"})
    body = _summary(tmp_path)
    assert (body["commit"], body["tree"]) == ("", "")
    assert body["verdict"] == "pass"


def test_every_step_has_a_typed_lowercase_outcome_beside_the_legacy_status(repo: Git, tmp_path: Path) -> None:
    log = _opened(repo, tmp_path)
    _finished(log, ["a", "b", "c", "d"], reused=("c",), results={"a": "pass", "b": "FAIL", "d": "stop"}, state="FAIL (exit 1)")
    assert _step_words(tmp_path, "outcome") == {"a": "pass", "b": "fail", "c": "reused", "d": "unknown"}
    assert _step_words(tmp_path, "status") == {"a": "pass", "b": "FAIL", "c": "skipped", "d": "stop"}


def test_a_skip_without_a_receipt_is_skipped_not_reused(repo: Git, tmp_path: Path) -> None:
    log = _opened(repo, tmp_path)
    log.plan(["a"], {"a": "skipped a: not in this scope"}, {})
    assert _step_words(tmp_path, "outcome") == {"a": "skipped"}


def test_expected_and_executed_ids_are_listed(repo: Git, tmp_path: Path) -> None:
    log = _opened(repo, tmp_path)
    _finished(log, ["a", "b", "c"], reused=("c",), results={"a": "pass", "b": "pass"})
    body = _summary(tmp_path)
    assert body["expected"] == ["a", "b", "c"]
    assert body["executed"] == ["a", "b"]
    assert body["reused"] == ["c"]
    assert body["missing"] == []
    assert body["verdict"] == "pass"


def test_a_run_where_every_required_check_was_skipped_is_not_a_pass(repo: Git, tmp_path: Path) -> None:
    log = _opened(repo, tmp_path)
    log.plan(["a", "b"], {"a": "skipped a: scope", "b": "skipped b: scope"}, {})
    log.finish("ok")
    body = _summary(tmp_path)
    assert body["executed"] == []
    assert body["missing"] == ["a", "b"]
    assert body["verdict"] == "incomplete"


def test_one_skipped_check_among_passes_is_not_a_pass(repo: Git, tmp_path: Path) -> None:
    log = _opened(repo, tmp_path)
    log.plan(["a", "b"], {"b": "skipped b: scope"}, {})
    log.mark("a", "pass", 1)
    log.finish("ok")
    body = _summary(tmp_path)
    assert (body["missing"], body["verdict"]) == (["b"], "incomplete")


def test_a_run_that_expected_nothing_is_not_a_pass(repo: Git, tmp_path: Path) -> None:
    log = _opened(repo, tmp_path)
    log.plan([], {}, {})
    log.finish("ok")
    assert _summary(tmp_path)["verdict"] == "incomplete"


def test_a_failed_step_makes_the_verdict_fail_and_a_live_run_is_running(repo: Git, tmp_path: Path) -> None:
    log = _opened(repo, tmp_path)
    log.plan(["a", "b"], {}, {})
    assert _summary(tmp_path)["verdict"] == "running"
    log.mark("a", "FAIL", 1)
    log.mark("b", "pass", 1)
    log.finish("FAIL (exit 1)")
    assert _summary(tmp_path)["verdict"] == "fail"


def test_an_interrupted_run_is_incomplete(repo: Git, tmp_path: Path) -> None:
    log = _opened(repo, tmp_path)
    log.plan(["a", "b"], {}, {})
    log.mark("a", "pass", 1)
    log.finish("interrupted")
    assert _summary(tmp_path)["verdict"] == "incomplete"


def test_the_legacy_top_level_fields_are_kept(repo: Git, tmp_path: Path) -> None:
    log = _opened(repo, tmp_path)
    _finished(log, ["a"], results={"a": "pass"})
    body = _summary(tmp_path)
    for key in ("run", "state", "worktree", "logs", "started", "seconds", "load_average", "rerun", "steps"):
        assert key in body
    assert body["state"] == "ok"


def test_the_history_reads_both_the_legacy_and_the_lowercase_failure(tmp_path: Path) -> None:
    rows = [{"step": "t", "status": s, "seconds": n} for n, s in enumerate(["pass", "FAIL", "fail", "skipped"], start=1)]
    assert trend(rows, "t") == [1, 2, 3]
