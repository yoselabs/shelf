from __future__ import annotations

import os
import re
import subprocess
import sys
import textwrap
from typing import TYPE_CHECKING

import pytest
from gate_runner.compact import outline
from gate_runner.steps import Report, Step, render

if TYPE_CHECKING:
    from pathlib import Path

FAKE = textwrap.dedent(
    """\
    #!/bin/sh
    case "$1" in
      ok|ok2) echo "ok output" ;;
      skip) echo "skipped lint: no file changed" ;;
      fail) echo "boom: the reason"; exit 3 ;;
    esac
    """
)


@pytest.fixture(autouse=True)
def _compact(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("GATE_VERBOSE")


@pytest.fixture
def fake(tmp_path: Path) -> str:
    path = tmp_path / "fake-just"
    path.write_text(FAKE)
    path.chmod(0o755)
    return str(path)


def _steps(fake: str, *names: str, **env: str) -> subprocess.CompletedProcess[str]:
    cmd = [sys.executable, "-m", "gate_runner", "steps", "--runner", fake, *names]
    return subprocess.run(cmd, capture_output=True, text=True, check=False, env={**os.environ, **env})


def test_a_green_gate_prints_one_summary_line(fake: str) -> None:
    done = _steps(fake, "ok", "ok2", "skip")
    assert done.returncode == 0
    assert re.fullmatch(r"gate ok: 3 steps \(1 skipped\), \d+s\n", done.stderr), done.stderr


def test_a_red_gate_prints_only_the_failing_step_its_log_and_the_summary(fake: str) -> None:
    done = _steps(fake, "ok", "fail")
    assert done.returncode == 1
    lines = done.stderr.splitlines()
    assert len(lines) == 2, done.stderr
    assert re.fullmatch(r"FAIL fail \(exit 3\) \d+s \| log \S+gate-logs/\S+/fail\.log \| rerun: just fail", lines[0])
    assert re.fullmatch(r"gate FAIL: fail \(1 of 2 steps\), \d+s", lines[1])
    assert "boom" not in done.stderr


def test_the_environment_brings_back_every_step_line(fake: str) -> None:
    done = _steps(fake, "ok", GATE_VERBOSE="1")
    assert re.search(r"^gate ok: pass \d+s$", done.stderr, re.MULTILINE)
    assert re.search(r"^gate ok \| 1 ok \| \d+s$", done.stderr, re.MULTILINE)


def test_the_failing_test_ids_ride_with_a_red_step() -> None:
    log = "noise\nFAILED tests/test_a.py::test_x - assert 1\nmore noise\n"
    lines = outline(Report((Step("test", 1, 4, log, log_path="/logs/test.log"), Step("lint", 0, 1, "")), 5))
    assert lines == [
        "FAIL test (exit 1) 4s | log /logs/test.log | rerun: just test",
        "FAILED tests/test_a.py::test_x - assert 1",
        "gate FAIL: test (1 of 2 steps), 5s",
    ]


def test_a_label_names_the_step_and_a_step_not_judged_is_said() -> None:
    steps = (Step("lint", 1, 1, "", log_path="/l"), Step("test", 125, 0, "", stopped=True))
    assert outline(Report(steps, 2), labels={"lint": "backend:lint"}) == [
        "FAIL backend:lint (exit 1) 1s | log /l | rerun: just lint",
        "not judged (stopped by --fail-fast): test",
        "gate FAIL: backend:lint (1 of 2 steps), 2s",
    ]


def test_a_step_that_did_nothing_though_told_to_run_is_a_warning() -> None:
    lines = outline(Report((Step("deps", 0, 1, "gate-note: 0 pkgs reached\n"),), 1), why={"deps": "run deps: changed files unknown"})
    assert lines == ["WARN deps did nothing though told to run", "gate ok: 1 steps, 1s"]


def test_steps_skipped_by_a_receipt_name_the_run_warm() -> None:
    steps = (
        Step("lint", 0, 0, "skipped lint: receipt 1a2b3c4d\n"),
        Step("test", 0, 3, ""),
        Step("types", 0, 0, "skipped types: none of *.py changed\n"),
    )
    assert outline(Report(steps, 3)) == ["gate ok: 3 steps (2 skipped; warm: 1 by receipt, not a cold baseline), 3s"]


def test_queue_wait_is_named_apart_from_work_time_green_and_red() -> None:
    assert outline(Report((Step("lint", 0, 1, ""),), 4, queued=95)) == ["gate ok: 1 steps, 4s work, queued 95s"]
    red = outline(Report((Step("lint", 1, 1, "", log_path="/l"),), 4, queued=7))
    assert red[-1] == "gate FAIL: lint (1 of 1 steps), 4s work, queued 7s"


def test_no_queue_wait_leaves_the_total_line_as_it_was() -> None:
    assert outline(Report((Step("lint", 0, 1, ""),), 4)) == ["gate ok: 1 steps, 4s"]


def test_a_gate_that_queued_says_so_in_the_verbose_total_too() -> None:
    shown = render(Report((Step("lint", 0, 1, ""),), 4, queued=95), step_budget=60.0, gate_budget=180.0)
    assert shown[-1].endswith("| 4s work, queued 95s")


@pytest.mark.parametrize("verbose", [False, True])
def test_every_unjudged_cpu_time_reaches_the_gate_summary_without_truncation(*, verbose: bool) -> None:
    names = [f"tests/test_costly.py::test_{index}_{'long_name' * 30}" for index in range(12)]
    notes = [f"{name}: not judged: machine overloaded; 15.2s of CPU against 10s" for name in names]
    log = "\n".join(["noise"] * 30 + notes + notes + ["noise"] * 30)
    report = Report((Step("test", 0, 1, log),), 1)
    lines = render(report, step_budget=60, gate_budget=180) if verbose else outline(report)
    for note in notes:
        assert lines.count(note) == 1
