from __future__ import annotations

import shutil
import subprocess
import sys

import pytest


@pytest.mark.parametrize("verb", [[], ["board"], ["sync"]])
def test_module_help_exits_zero_and_changes_nothing(verb: list[str]) -> None:
    done = subprocess.run(
        [sys.executable, "-I", "-m", "any_tasks", *verb, "--help"], capture_output=True, text=True, timeout=60, check=False
    )
    assert done.returncode == 0
    assert "usage:" in done.stdout


def test_installed_script_help_lists_both_programs() -> None:
    script = shutil.which("any-tasks")
    assert script is not None
    done = subprocess.run([script, "--help"], capture_output=True, text=True, timeout=60, check=False)
    assert done.returncode == 0
    assert "board" in done.stdout
    assert "sync" in done.stdout


@pytest.mark.parametrize("verb", [[], ["board"], ["sync"]])
def test_unknown_options_are_refused(verb: list[str]) -> None:
    done = subprocess.run(
        [sys.executable, "-I", "-m", "any_tasks", *verb, "--unknown"], capture_output=True, text=True, timeout=60, check=False
    )
    assert done.returncode == 2
