from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest
from gate_runner.steps import run_steps

HERE = Path(__file__).parent
HOOK = {
    "PRE_COMMIT": "1",
    "PRE_COMMIT_TO_REF": "0" * 39 + "1",
    "PRE_COMMIT_FROM_REF": "0" * 40,
    "GATE_FAIL_FAST": "1",
    "GATE_SLOTS": "0",
}


@pytest.mark.parametrize("opens", ["", "opens"])
def test_steps_drop_inherited_pythonpath_before_adding_their_own(tmp_path: Path, opens: str) -> None:
    runner = tmp_path / "runner"
    runner.write_text('#!/bin/sh\nprintf "%s" "${PYTHONPATH-unset}"\n')
    runner.chmod(0o755)
    folder = tmp_path / opens if opens else None
    report = run_steps(["typecheck"], env={**os.environ, "PYTHONPATH": "/harness"}, runner=str(runner), opens=folder)
    assert report.steps[0].returncode == 0
    assert report.steps[0].log == (str(folder) if folder else "unset")


def test_a_test_starts_outside_the_checkout_that_runs_the_suite() -> None:
    assert subprocess.run(["git", "rev-parse", "--git-dir"], capture_output=True, check=False).returncode != 0


@pytest.mark.slow(budget=90, reason="a whole pytest session in a subprocess: 8 s alone, 38 s at load 14 (shelf-2rdv)")
def test_the_golden_inputs_tests_pass_under_a_pre_push_hooks_environment() -> None:
    target = f"{HERE / 'test_inputs.py'}::test_a_skipped_step_names_its_receipt"
    done = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "--tb=short", "-p", "no:cacheprovider", "-p", "no:xdist", target],
        env={**os.environ, **HOOK, "GATE_RUNNER_LEASED": str(os.getpid())},
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0, done.stdout[-1500:]
