"""One green gate per tree: `steps` on a tree that already passed `check` starts nothing, whoever asks (hook, agent, second run)."""

from __future__ import annotations

import subprocess
import sys
from typing import TYPE_CHECKING, Protocol

import pytest

if TYPE_CHECKING:
    from pathlib import Path


class Git(Protocol):
    root: Path
    env: dict[str, str]

    def git(self, *args: str) -> str: ...

    def write(self, rel: str, text: str) -> None: ...

    def commit(self, message: str = "c") -> None: ...


def _gate(repo: Git, verb: list[str], tmp_path: Path) -> subprocess.CompletedProcess[str]:
    env = {**repo.env, "GATE_LEASE_ROOT": str(tmp_path / "leases"), "GATE_LOG_ROOT": str(tmp_path / "logs")}
    return subprocess.run([sys.executable, "-m", "gate_runner", *verb], cwd=repo.root, env=env, capture_output=True, text=True, check=False)


@pytest.fixture
def runner(tmp_path: Path) -> Path:
    """A step runner that leaves one line per step it was asked to run."""
    script = tmp_path / "step.sh"
    script.write_text(f'#!/bin/sh\necho "$1" >> "{tmp_path / "ran.log"}"\n')
    script.chmod(0o755)
    return script


def _ran(tmp_path: Path) -> list[str]:
    log = tmp_path / "ran.log"
    return log.read_text().split() if log.exists() else []


def _steps(repo: Git, runner: Path, tmp_path: Path, *extra: str) -> subprocess.CompletedProcess[str]:
    return _gate(repo, ["steps", "--repo", str(repo.root), "--runner", str(runner), *extra, "lint", "test"], tmp_path)


def _pass(repo: Git, tmp_path: Path) -> None:
    for verb in (["start"], ["passed", "--gate", "check"]):
        _gate(repo, [*verb[:1], "--repo", str(repo.root), *verb[1:]], tmp_path)


def test_a_second_gate_on_a_tree_that_passed_starts_no_step(repo: Git, runner: Path, tmp_path: Path) -> None:
    _pass(repo, tmp_path)
    done = _steps(repo, runner, tmp_path)
    assert (done.returncode, _ran(tmp_path)) == (0, [])
    assert "already passed `check`" in done.stderr


def test_a_tree_gated_dirty_and_then_committed_is_the_same_tree(repo: Git, runner: Path, tmp_path: Path) -> None:
    repo.write("app.py", "x = 2\n")
    _pass(repo, tmp_path)
    repo.commit("the change")
    assert (_steps(repo, runner, tmp_path).returncode, _ran(tmp_path)) == (0, [])


def test_an_edited_tree_has_no_receipt_and_gets_the_full_gate(repo: Git, runner: Path, tmp_path: Path) -> None:
    _pass(repo, tmp_path)
    repo.write("app.py", "x = 3\n")
    assert (_steps(repo, runner, tmp_path).returncode, sorted(_ran(tmp_path))) == (0, ["lint", "test"])


def test_the_release_gate_runs_every_step_whatever_the_receipt_says(repo: Git, runner: Path, tmp_path: Path) -> None:
    _pass(repo, tmp_path)
    assert (_steps(repo, runner, tmp_path, "--all").returncode, sorted(_ran(tmp_path))) == (0, ["lint", "test"])


def test_a_step_that_reads_more_than_the_tree_still_runs_on_a_green_tree(repo: Git, runner: Path, tmp_path: Path) -> None:
    repo.write(".config/gate-inputs.toml", '[wide]\ntest = "change-set: reads the commits since the base"\n')
    repo.commit("inputs")
    _pass(repo, tmp_path)
    assert (_steps(repo, runner, tmp_path).returncode, _ran(tmp_path)) == (0, ["test"])
