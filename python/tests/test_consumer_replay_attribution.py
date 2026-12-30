from __future__ import annotations

import sys
from dataclasses import replace
from typing import TYPE_CHECKING

import pytest

from tests.consumer_replay_fixtures import isolate_replay_scratch
from tests.test_consumer_replay import commands, consumers, fake_shelf, replay_in, run_git
from tests.test_consumer_smoke import fake_consumer
from tools.consumer_replay import consumer_replay as cr

_replay_scratch = pytest.fixture(autouse=True)(isolate_replay_scratch)

if TYPE_CHECKING:
    from pathlib import Path


def test_green_records_the_exact_consumer_commit_without_baseline(tmp_path: Path) -> None:
    result = replay_in(tmp_path)["consumers"]["consumer"]
    assert result.get("commit") == run_git(tmp_path / "root" / "consumer", "rev-parse", "origin/main")
    assert result.get("causes") == []
    assert not any(str(step["name"]).startswith("baseline") for step in result["steps"])


def test_engine_failures_are_new_without_running_baseline(tmp_path: Path) -> None:
    result = replay_in(tmp_path, "crash")["consumers"]["consumer"]
    assert result.get("causes", [])[0]["cause"] == "new with this release"
    assert not any(str(step["name"]).startswith("baseline") for step in result["steps"])


@pytest.mark.parametrize("baseline_exit", [0, 1, 124])
def test_red_gate_compares_same_commit_without_candidate_redirect(tmp_path: Path, baseline_exit: int) -> None:
    root = tmp_path / "root"
    root.mkdir()
    repo = fake_consumer(tmp_path).rename(root / "consumer")
    (repo / "justfile").write_text(
        'check: (steps "test" "lint-changed")\nsteps +names:\n    uv run python -m gate_runner steps {{ names }}\n'
    )
    setup = repo / ".config" / "blueprint" / "workspace-init"
    setup.parent.mkdir(parents=True)
    setup.write_text("touch .baseline-ready\n")
    run_git(repo, "add", ".")
    run_git(repo, "commit", "-qm", "gate")
    run_git(repo, "push", "-q", "origin", "HEAD:main")
    script = tmp_path / "gate.py"
    script.write_text(
        "import os, pathlib, subprocess, sys\n"
        "assert os.environ.get('GATE_TEST_PRIORITY') == '1'\n"
        "candidate = pathlib.Path('.replay-state').exists()\n"
        "if not candidate:\n"
        "    assert pathlib.Path('.baseline-ready').exists()\n"
        "    assert 'XDG_CONFIG_HOME' not in os.environ\n"
        "    assert sys.argv[-1] == 'test-all'\n"
        "print('FAILED tests/test_x.py::test_stopped - broken')\n"
        "if candidate: print('FAILED tests/test_x.py::test_new - broken')\n"
        "print('FAIL backend:test (exit 1) 1s | log test.log')\n"
        "print('audit-only rows failing')\n"
        f"sys.exit(1 if candidate else {baseline_exit})\n"
    )
    wired = replace(commands(tmp_path, "ok"), check=(sys.executable, str(script)), steps=(sys.executable, str(script)))
    record = cr.replay(fake_shelf(tmp_path), "HEAD", consumers("consumer"), root, wired)
    result = record["consumers"]["consumer"]
    assert record["green"] is False
    causes = {cause["failure"]: cause["cause"] for cause in result.get("causes", [])}
    assert causes["test:tests/test_x.py::test_new"] == ("unknown" if baseline_exit == 124 else "new with this release")
    assert causes["test:tests/test_x.py::test_stopped"] == (
        "unknown" if baseline_exit == 124 else "already failing without it" if baseline_exit else "new with this release"
    )
    assert not result["flags"][0].endswith("audit-only rows failing")
    assert "test_new" in result["flags"][0]
    assert any(step["name"] == "baseline:test" for step in result["steps"])


def test_test_ids_are_read_from_kept_logs_beyond_stdout_tail(tmp_path: Path) -> None:
    root = tmp_path / "root"
    root.mkdir()
    fake_consumer(tmp_path).rename(root / "consumer")
    script = tmp_path / "logged_gate.py"
    script.write_text(
        "import pathlib, subprocess, sys\n"
        "if not pathlib.Path('.replay-state').exists(): sys.exit(0)\n"
        "git = subprocess.check_output(['git', 'rev-parse', '--absolute-git-dir'], text=True).strip()\n"
        "run = pathlib.Path(git, 'gate-logs', 'run'); run.mkdir(parents=True)\n"
        "(run / 'test.log').write_text('FAILED tests/test_hidden.py::test_in_log - failure\\n' + 'noise\\n' * 60)\n"
        "print('FAIL backend:test (exit 1) 1s | log test.log')\n"
        "sys.exit(1)\n"
    )
    wired = replace(commands(tmp_path, "ok"), check=(sys.executable, str(script)), steps=(sys.executable, str(script)))
    result = cr.replay(fake_shelf(tmp_path), "HEAD", consumers("consumer"), root, wired)["consumers"]["consumer"]
    assert result.get("causes") == [
        {"failure": "test:tests/test_hidden.py::test_in_log", "cause": "new with this release", "baseline": "baseline:test"}
    ]
    assert "test_in_log" in result["flags"][0]


@pytest.mark.parametrize("problem", ["missing", "setup", "stopped"])
def test_unavailable_baseline_is_unknown(tmp_path: Path, problem: str) -> None:
    root = tmp_path / "root"
    root.mkdir()
    repo = fake_consumer(tmp_path).rename(root / "consumer")
    if problem == "setup":
        setup = repo / ".config" / "blueprint" / "workspace-init"
        setup.parent.mkdir(parents=True)
        setup.write_text("exit 1\n")
        run_git(repo, "add", ".")
        run_git(repo, "commit", "-qm", "setup")
        run_git(repo, "push", "-q", "origin", "HEAD:main")
    said = "print('FAIL lint (exit 1) 1s | log lint.log'); raise SystemExit(1)"
    wired = replace(commands(tmp_path, "ok"), check=(sys.executable, "-c", said))
    if problem == "stopped":
        wired = replace(wired, steps=(sys.executable, "-c", "raise SystemExit(130)"))
    result = cr.replay(fake_shelf(tmp_path), "HEAD", consumers("consumer"), root, wired)["consumers"]["consumer"]
    assert result.get("causes", [])[0]["cause"] == "unknown"
    assert any(step["name"] == "baseline:lint" for step in result["steps"])


def test_a_red_step_without_test_ids_does_not_claim_findings_match(tmp_path: Path) -> None:
    root = tmp_path / "root"
    root.mkdir()
    fake_consumer(tmp_path).rename(root / "consumer")
    said = "print('FAIL lint (exit 1) 1s | log lint.log'); raise SystemExit(1)"
    wired = replace(commands(tmp_path, "ok"), check=(sys.executable, "-c", said), steps=(sys.executable, "-c", said))
    result = cr.replay(fake_shelf(tmp_path), "HEAD", consumers("consumer"), root, wired)["consumers"]["consumer"]
    assert result.get("causes", [])[0]["cause"] == "already failing without it (findings not compared)"


def test_apply_verification_compares_each_failed_unit_step(tmp_path: Path) -> None:
    root = tmp_path / "root"
    root.mkdir()
    fake_consumer(tmp_path).rename(root / "consumer")
    wired = commands(tmp_path, "verify-red")
    script = tmp_path / "engine.py"
    text = script.read_text(encoding="utf-8")
    script.write_text(text.replace("step lint, test fails", "step backend:test, repo:ui-browser, frontend:frontend::lint fails"))
    baseline = (
        "import pathlib, sys; assert not pathlib.Path('.replay-state').exists(); "
        "assert sys.argv[-1] in {'test-all', 'ui-browser', 'frontend::lint'}"
    )
    wired = replace(wired, steps=(sys.executable, "-c", baseline))
    record = cr.replay(fake_shelf(tmp_path), "HEAD", consumers("consumer"), root, wired)
    result = record["consumers"]["consumer"]
    assert record["green"] is False
    assert {cause["failure"] for cause in result.get("causes", [])} == {"test", "ui-browser", "frontend::lint"}
    assert {cause["cause"] for cause in result.get("causes", [])} == {"new with this release"}
    assert [step["recipe"] for step in result["steps"] if "recipe" in step] == ["test-all", "ui-browser", "frontend::lint"]


@pytest.mark.parametrize(
    ("gate_step", "cause", "baseline"),
    [
        ("blueprint", "new with this release", False),
        ("test", "already failing without it (findings not compared)", True),
    ],
)
def test_engine_traceback_is_distinct_from_a_test_traceback(tmp_path: Path, gate_step: str, cause: str, *, baseline: bool) -> None:
    root = tmp_path / "root"
    root.mkdir()
    fake_consumer(tmp_path).rename(root / "consumer")
    said = (
        f"print('FAIL {gate_step} (exit 1) 1s | log step.log'); "
        "print('Traceback (most recent call last):'); print('BlueprintError: engine broke'); raise SystemExit(1)"
    )
    wired = replace(commands(tmp_path, "ok"), check=(sys.executable, "-c", said), steps=(sys.executable, "-c", "raise SystemExit(1)"))
    result = cr.replay(fake_shelf(tmp_path), "HEAD", consumers("consumer"), root, wired)["consumers"]["consumer"]
    assert result.get("causes", [])[0]["cause"] == cause
    assert any(str(step["name"]).startswith("baseline") for step in result["steps"]) is baseline
