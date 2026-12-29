from __future__ import annotations

import os
import subprocess
import sys
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pathlib import Path

LONG = "import pytest\n\n\n@pytest.mark.long\ndef test_slow_one():\n    pass\n\n\ndef test_quick_one():\n    pass\n"


def _run(repo: Path, *command: str) -> str:
    env = {name: value for name, value in os.environ.items() if not name.startswith(("GIT_", "PYTEST_"))}
    env["PYTEST_DISABLE_PLUGIN_AUTOLOAD"] = "1"
    return subprocess.run(command, cwd=repo, env=env, capture_output=True, text=True, check=True, timeout=60).stdout


def _git(repo: Path, *args: str) -> None:
    _run(repo, "git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "core.hooksPath=/dev/null", *args)


def test_long_tests_run_only_in_the_test_files_the_change_edits(tmp_path: Path) -> None:
    (tmp_path / "pyproject.toml").write_text('[tool.pytest.ini_options]\nmarkers = ["long: slow"]\n', encoding="utf-8")
    (tmp_path / "test_edited.py").write_text(LONG, encoding="utf-8")
    (tmp_path / "test_untouched.py").write_text(LONG, encoding="utf-8")
    _git(tmp_path, "init", "-q", "-b", "main")
    _git(tmp_path, "add", "-A")
    _git(tmp_path, "commit", "-qm", "base")
    _git(tmp_path, "update-ref", "refs/remotes/origin/main", "main")
    _git(tmp_path, "checkout", "-qb", "topic")
    (tmp_path / "test_edited.py").write_text(LONG + "\n# edited\n", encoding="utf-8")
    _git(tmp_path, "commit", "-qam", "edit")

    listed = _run(
        tmp_path,
        sys.executable,
        "-m",
        "pytest",
        "-p",
        "gate_runner_python.lanes_plugin",
        "-p",
        "no:cacheprovider",
        "--gate-runner-skip-long",
        "--collect-only",
        "-q",
    )

    collected = sorted(line for line in listed.splitlines() if "::" in line)
    assert collected == [
        "test_edited.py::test_quick_one",
        "test_edited.py::test_slow_one",
        "test_untouched.py::test_quick_one",
    ]
