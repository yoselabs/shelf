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
