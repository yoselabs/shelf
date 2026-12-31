from __future__ import annotations

import os
import shutil
import subprocess
from typing import TYPE_CHECKING

import pytest

if TYPE_CHECKING:
    from pathlib import Path


class Git:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.env = {
            "PATH": os.environ["PATH"],
            "HOME": str(root),
            "LC_ALL": "C.UTF-8",
            "GIT_CONFIG_GLOBAL": "/dev/null",
            "GIT_CONFIG_SYSTEM": "/dev/null",
            "GIT_AUTHOR_NAME": "t",
            "GIT_AUTHOR_EMAIL": "t@example.invalid",
            "GIT_COMMITTER_NAME": "t",
            "GIT_COMMITTER_EMAIL": "t@example.invalid",
            "GATE_RUN_HISTORY": str(root.parent / "machine" / "runs.jsonl"),
        }

    def git(self, *args: str) -> str:
        return subprocess.run(["git", *args], cwd=self.root, env=self.env, capture_output=True, text=True, check=True).stdout.strip()

    def write(self, rel: str, text: str) -> None:
        (self.root / rel).parent.mkdir(parents=True, exist_ok=True)
        (self.root / rel).write_text(text)

    def commit(self, message: str = "c") -> None:
        self.git("add", "-A")
        self.git("commit", "-q", "-m", message)


@pytest.fixture(scope="session")
def gate_repo_seed(tmp_path_factory: pytest.TempPathFactory) -> Path:
    root = tmp_path_factory.mktemp("gate-repo-seed")
    made = Git(root)
    made.git("init", "-q", "-b", "main")
    made.write("app.py", "x = 1\n")
    made.commit("first")
    return root


@pytest.fixture
def repo(tmp_path: Path, gate_repo_seed: Path) -> Git:
    return Git(shutil.copytree(gate_repo_seed, tmp_path / "repo"))


_OUTER = ("PRE_COMMIT", "GATE_", "GATE_RUNNER")


@pytest.fixture(autouse=True)
def _private_gate_lease(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("PYTEST_DEBUG_TEMPROOT", str(tmp_path))
    for name in [name for name in os.environ if name.startswith(_OUTER)]:
        monkeypatch.delenv(name)
    monkeypatch.setenv("GATE_VERBOSE", "1")
    monkeypatch.setenv("GATE_LEASE_ROOT", str(tmp_path / "gate-leases"))
    monkeypatch.setenv("GATE_LOG_ROOT", str(tmp_path / "gate-logs"))
    monkeypatch.setenv("GATE_RUN_HISTORY", str(tmp_path / "machine" / "runs.jsonl"))
