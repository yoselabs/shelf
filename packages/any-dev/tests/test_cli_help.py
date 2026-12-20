"""The `any-dev` console script: `any-dev --help` exits 0 and names every verb."""

from __future__ import annotations

import shutil
import subprocess
import sys


def test_any_dev_help_exits_zero_and_lists_the_verbs() -> None:
    run = subprocess.run([sys.executable, "-m", "any_dev", "--help"], capture_output=True, text=True, timeout=60, check=False)
    assert run.returncode == 0
    for verb in ("up", "stop", "restart", "status", "open", "logs"):
        assert verb in run.stdout


def test_the_installed_any_dev_script_help_exits_zero() -> None:
    script = shutil.which("any-dev")
    if script is None:
        return
    run = subprocess.run([script, "--help"], capture_output=True, text=True, timeout=60, check=False)
    assert run.returncode == 0
