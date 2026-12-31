from __future__ import annotations

import fcntl
import json
import os
import shutil
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Protocol, TypedDict

import pytest
from gate_runner import machine_history, runlog
from gate_runner.history import RUN, read, top_steps, trend
from gate_runner.machine_history import MAX_BYTES
from gate_runner.runlog import KEEP_RUNS, RunLog, open_run
from gate_runner.slot_queue import estimate
from gate_runner.slot_session import SlotSession


class Git(Protocol):
    root: Path

    def git(self, *args: str) -> str: ...

    def write(self, rel: str, text: str) -> None: ...


@pytest.mark.parametrize("names", [("test", "coverage"), ("coverage",)])
def test_waits_accumulate_across_sessions_and_steps_without_recounting_a_session(tmp_path: Path, names: tuple[str, ...]) -> None:
    target = tmp_path / "runs.jsonl"
    log = RunLog(tmp_path, tmp_path, "run", tmp_path, ["gate"], "just", machine_path=target)
    log.plan(names, {}, {})
    for step in names:
        env = {"GATE_DETAIL_DIR": str(tmp_path), "GATE_STEP": step}
        first = SlotSession(lambda _: None, lambda _: None, env)
        first.record(wait=201.0, ran=1, total=1)
        first.record(wait=0.0, ran=1, total=1)
        later = SlotSession(lambda _: None, lambda _: None, env)
        later.record(wait=0.003, ran=1, total=1)
        log.mark(step, "pass", 231)
    log.finish("ok")
    row = json.loads(target.read_text())
    assert row["test_wait_seconds"] == pytest.approx(201.003 * len(names))
    assert row["suites_run"] == 3 * len(names)
    assert estimate(target, 3 * len(names)) == pytest.approx(29.997 * len(names))


def test_concurrent_metric_writers_sum_every_acquisition(tmp_path: Path) -> None:
    def record(number: int) -> None:
        env = {"GATE_DETAIL_DIR": str(tmp_path), "GATE_STEP": f"test-{number}"}
        assert machine_history.record_metrics(env, wait=2.0, ran=1, total=1) is None

    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(record, range(20)))
    found = machine_history.metrics(tmp_path)
    assert isinstance(found, dict)
    assert found["wait_seconds"] == pytest.approx(40.0)
    assert found["suites_run"] == 20


def test_an_inherited_test_slot_has_no_wait(tmp_path: Path) -> None:
    env = {"GATE_RUNNER_TEST_PID": str(os.getpid()), "GATE_LEASE_ROOT": str(tmp_path)}
    with SlotSession(lambda _: None, lambda _: None, env) as session:
        assert session.acquire(tmp_path, slots=1, env=env, label="nested", say=lambda _: None) == pytest.approx(0.0)
    assert not (tmp_path / "test-queue").exists()


class MachineRow(TypedDict):
    repo: str
    commit: str
    verdict: str
    seconds: int
    at: str
    steps: dict[str, dict[str, object]]
    gate_wait_seconds: float
    test_wait_seconds: float
    suites_run: int | None
    suites_total: int | None
    test_detail: dict[str, object] | None
    load: dict[str, float]
    state: str


def _machine_rows(target: Path, state: str, count: int = 1) -> list[MachineRow]:
    until = time.monotonic() + 5
    rows: list[MachineRow]
    while time.monotonic() < until:
        try:
            rows = [json.loads(line) for line in target.read_text(encoding="utf-8").splitlines() if line.strip()]
        except (FileNotFoundError, json.JSONDecodeError):
            rows = []
        if len(rows) >= count and rows[-1]["state"] == state:
            return rows
        threading.Event().wait(0.01)
    pytest.fail(f"no {state} machine history in {target}")


def _run(repo: Path, root: Path, number: int, seconds: dict[str, int], monkeypatch: pytest.MonkeyPatch) -> str:
    monkeypatch.setattr(runlog, "_run_id", lambda: f"20261201-0000{number:02d}-1")
    log = open_run(repo, {"GATE_LOG_ROOT": str(root), "GATE_RUN_HISTORY": str(root / "machine.jsonl")}, argv=["gate"], runner="just")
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


def test_history_write_failure_is_reported_without_changing_the_verdict(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    log = RunLog(tmp_path / "run", tmp_path, "run", tmp_path, ["just", "check"], "just")
    log.folder.mkdir()
    log.plan(["lint"], {}, {})
    log.mark("lint", "pass")
    (tmp_path / "history.jsonl").mkdir()
    log.finish("ok")
    assert log.verdict == "pass"
    error = capsys.readouterr().err
    assert "history.jsonl" in error
    assert "directory" in error.lower()


def test_a_torn_history_line_explains_what_was_dropped(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    (tmp_path / "history.jsonl").write_text('{"step": "a"}\nbroken\n')
    assert read(tmp_path) == [{"step": "a"}]
    error = capsys.readouterr().err
    assert "history.jsonl:2" in error
    assert "JSON" in error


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
    log = open_run(
        repo.root,
        {"GATE_LOG_ROOT": str(tmp_path / "logs"), "GATE_RUN_HISTORY": str(tmp_path / "runs.jsonl"), "PATH": os.environ["PATH"]},
        argv=["gate"],
        runner="just",
    )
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
    assert body["schema"] == 3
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
    log = open_run(
        tmp_path / "plain",
        {"GATE_LOG_ROOT": str(tmp_path / "logs"), "GATE_RUN_HISTORY": str(tmp_path / "runs.jsonl")},
        argv=["gate"],
        runner="just",
    )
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


def test_machine_history_survives_the_worktree_and_keeps_the_complete_run(tmp_path: Path, repo: Git) -> None:
    cache = tmp_path / "cache"
    logs = tmp_path / "ephemeral"
    env = {"GATE_LOG_ROOT": str(logs), "XDG_CACHE_HOME": str(cache)}
    env["PATH"] = os.environ["PATH"]
    log = open_run(repo.root, env, argv=["gate"], runner="just")
    assert log is not None
    log.plan(["test", "lint"], {}, {})
    detail = {"slowest": [{"test": "tests/test_a.py::test_a", "seconds": 2.5}]}
    (log.folder / "test.detail.json").write_text(json.dumps(detail))
    (log.folder / "test.metrics.json").write_text(json.dumps({"wait_seconds": 1.25, "suites_run": 2, "suites_total": 3}))
    log.gate_wait_seconds = 0.75
    log.mark("test", "pass", 4)
    log.mark("lint", "pass", 1)
    log.finish("ok")
    rows = _machine_rows(cache / "gate-runner" / "runs.jsonl", "ok")
    [row] = rows
    assert row["repo"] == str(repo.root)
    assert row["commit"] == repo.git("rev-parse", "HEAD")
    assert row["verdict"] == "pass"
    assert row["seconds"] >= 0
    assert row["at"]
    assert row["steps"]["test"]["seconds"] == 4
    assert row["steps"]["lint"]["seconds"] == 1
    assert row["gate_wait_seconds"] == pytest.approx(0.75)
    assert row["test_wait_seconds"] == pytest.approx(1.25)
    assert (row["suites_run"], row["suites_total"]) == (2, 3)
    assert row["test_detail"] == detail
    assert set(row["load"]) == {"start", "end", "max"}
    shutil.rmtree(logs)
    assert (cache / "gate-runner" / "runs.jsonl").is_file()


def test_machine_history_override_rotates_and_records_even_an_empty_run(tmp_path: Path) -> None:
    target = tmp_path / "private" / "runs.jsonl"
    env = {"GATE_LOG_ROOT": str(tmp_path / "logs"), "GATE_RUN_HISTORY": str(target)}
    for state in ("busy", "interrupted"):
        log = open_run(tmp_path, env, argv=["gate"], runner="just")
        assert log is not None
        log.finish(state)
        _machine_rows(target, state)
        if state == "busy":
            with target.open("a") as sink:
                sink.write(" " * MAX_BYTES)
    [first] = _machine_rows(target.with_suffix(".jsonl.1"), "busy")
    [last] = [json.loads(line) for line in target.read_text().splitlines()]
    assert first["state"] == "busy"
    assert last["state"] == "interrupted"
    assert last["suites_run"] is None
    assert last["test_detail"] is None


def test_machine_history_cannot_hold_up_or_fail_the_gate(tmp_path: Path) -> None:
    target = tmp_path / "runs.jsonl"
    env = {"GATE_LOG_ROOT": str(tmp_path / "logs"), "GATE_RUN_HISTORY": str(target)}
    log = open_run(tmp_path, env, argv=["gate"], runner="just")
    assert log is not None
    with target.with_suffix(".jsonl.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        began = time.monotonic()
        log.finish("ok")
        assert time.monotonic() - began < 0.5
        _machine_rows(target, "ok")


def test_an_unwritable_machine_history_cannot_change_the_verdict(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    target = tmp_path / "a-file"
    target.touch()
    log = open_run(
        tmp_path, {"GATE_LOG_ROOT": str(tmp_path / "logs"), "GATE_RUN_HISTORY": str(target / "runs.jsonl")}, argv=["gate"], runner="just"
    )
    assert log is not None
    _finished(log, ["lint"], results={"lint": "pass"})
    assert log.verdict == "pass"
    error = capsys.readouterr().err
    assert "runs.jsonl" in error
    assert "File exists" in error


def test_concurrent_pool_writers_keep_every_decision(tmp_path: Path) -> None:
    def record(number: int) -> None:
        env = {"GATE_DETAIL_DIR": str(tmp_path), "GATE_STEP": f"test-{number}"}
        assert machine_history.record_pool(env, {"workers": number}) is None

    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(record, range(20)))
    found = machine_history.pools(tmp_path)
    assert len(found) == 20
    assert {row["workers"] for row in found} == set(range(20))
    assert {row["step"] for row in found} == {f"test-{number}" for number in range(20)}


@pytest.mark.parametrize("broken", ["missing", "invalid", "unreadable"])
def test_missing_or_broken_pool_evidence_preserves_the_verdict(tmp_path: Path, capsys: pytest.CaptureFixture[str], broken: str) -> None:
    target = tmp_path / "runs.jsonl"
    log = open_run(tmp_path, {"GATE_LOG_ROOT": str(tmp_path / "logs"), "GATE_RUN_HISTORY": str(target)}, argv=["gate"], runner="just")
    assert log is not None
    pools = log.folder / "test.pools.jsonl"
    if broken == "invalid":
        pools.write_text('{"workers": 2}\nbroken\n{"workers": 3}\n')
    elif broken == "unreadable":
        pools.mkdir()
    _finished(log, ["test"], results={"test": "pass"})
    row = json.loads(target.read_text())
    assert row["test_pools"] == ([{"workers": 2}, {"workers": 3}] if broken == "invalid" else [])
    assert row["verdict"] == "pass"
    if broken != "missing":
        assert "test.pools.jsonl" in capsys.readouterr().err


@pytest.mark.parametrize("lost", ["summary", "detail", "root"])
def test_unavailable_run_evidence_reports_the_path_and_reason(tmp_path: Path, capsys: pytest.CaptureFixture[str], lost: str) -> None:
    if lost == "root":
        (tmp_path / "blocked").touch()
        assert open_run(tmp_path, {"GATE_LOG_ROOT": str(tmp_path / "blocked" / "logs")}, argv=["gate"], runner="just") is None
        named = "blocked"
    else:
        folder = tmp_path / "run"
        folder.mkdir()
        log = RunLog(folder, tmp_path, "run", tmp_path, ["just", "check"], "just")
        if lost == "summary":
            (folder / "summary.json").mkdir()
            named = "summary.json"
        else:
            (folder / "lint.detail.json").write_text("broken")
            named = "lint.detail.json"
        log.plan(["lint"], {}, {})
        log.mark("lint", "pass")
        assert log.verdict == "running"
    error = capsys.readouterr().err
    assert named in error
    assert "could not" in error or "invalid" in error


def test_concurrent_summary_writers_keep_their_own_temporary_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    folder = tmp_path / "run"
    folder.mkdir()
    log = RunLog(folder, tmp_path, "run", tmp_path, ["just", "check"], "just")
    together = threading.Barrier(2)
    original = Path.replace

    def replace(path: Path, target: Path | str) -> Path:
        if path.parent == folder:
            together.wait(timeout=5)
        return original(path, target)

    monkeypatch.setattr(Path, "replace", replace)
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(log.write) for _ in range(2)]
        for future in futures:
            future.result(timeout=10)
    assert "could not write" not in capsys.readouterr().err
    assert json.loads((folder / "summary.json").read_text())["state"] == "running"


def test_overlapping_runs_from_separate_repos_append_complete_lines_to_one_machine_history(tmp_path: Path) -> None:
    target = tmp_path / "runs.jsonl"
    repos = [tmp_path / f"repo-{number}" for number in range(8)]
    for repo in repos:
        repo.mkdir()
        env = {"GATE_LOG_ROOT": str(repo / "logs"), "GATE_RUN_HISTORY": str(target)}
        log = open_run(repo, env, argv=["gate"], runner="just")
        assert log is not None
        _finished(log, ["lint"], results={"lint": "pass"})
    rows = _machine_rows(target, "ok", len(repos))
    assert len(rows) == len(repos)
    assert {row["repo"] for row in rows} == {str(repo) for repo in repos}
    assert all(row["verdict"] == "pass" for row in rows)
