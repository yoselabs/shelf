from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_gate_start_activity_does_not_reach_tests_that_copy_the_environment(tmp_path: Path) -> None:
    probe = f"import os, runpy\nrunpy.run_path({str(ROOT / 'conftest.py')!r})\nassert 'GATE_RUNNER_BUSY' not in dict(os.environ)\n"
    ran = subprocess.run(
        [sys.executable, "-I", "-c", probe],
        cwd=tmp_path,
        env={**os.environ, "GATE_RUNNER_BUSY": "13"},
        capture_output=True,
        text=True,
        check=False,
    )
    assert ran.returncode == 0, ran.stdout + ran.stderr


def test_a_test_that_judges_nothing_cannot_unjudge_the_gate_running_it(tmp_path: Path) -> None:
    note = tmp_path / "unjudged"
    ran = subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            "-q",
            "-p",
            "no:cacheprovider",
            "-c",
            str(ROOT / "pyproject.toml"),
            str(ROOT / "gate-runner-python/tests/test_collection_only.py"),
            "-k",
            "collection_only_still_fails",
        ],
        cwd=tmp_path,
        env={**os.environ, "GATE_RUNNER_UNJUDGED": str(note), "PYTEST_ADDOPTS": "", "PYTHONPATH": str(ROOT)},
        capture_output=True,
        text=True,
        check=False,
    )
    assert ran.returncode == 0, ran.stdout + ran.stderr
    assert not note.exists(), note.read_text(encoding="utf-8")
