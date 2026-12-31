from __future__ import annotations

import runpy
import subprocess
import sys

import pytest
from any_tasks import sync
from any_tasks.board import board
from blueprint.__main__ import main


def test_task_entry_points_forward_to_any_tasks(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[list[str] | None] = []

    def forwarded(argv: list[str] | None = None) -> int:
        calls.append(argv)
        return 7

    monkeypatch.setattr(sync, "main", forwarded)
    assert main(["task-sync", "--status"]) == 7
    assert calls == [["--status"]]
    monkeypatch.setattr(board, "main", forwarded)
    with pytest.raises(SystemExit) as stopped:
        runpy.run_module("blueprint.tasks_board", run_name="__main__")
    assert stopped.value.code == 7
    assert calls == [["--status"], None]


def _help(capsys: pytest.CaptureFixture[str], *argv: str) -> str:
    with pytest.raises(SystemExit) as stop:
        main([*argv, "--help"])
    assert stop.value.code == 0
    return capsys.readouterr().out


def test_the_top_level_help_names_the_verbs_and_calls_gate_the_steps_of_just_check(capsys: pytest.CaptureFixture[str]) -> None:
    out = _help(capsys)
    for word in ("apply", "relay", "parts", "gate", "task-sync", "steps of `just check`"):
        assert word in out
    for gone in ("survey", "recipe", "checkpoints", "template"):
        assert gone not in out


def test_help_runs_without_pytest_in_a_subprocess() -> None:
    script = """
import importlib.abc
import runpy
import sys

class WithoutPytest(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if fullname.split('.')[0] in {'pytest', '_pytest'}:
            raise ModuleNotFoundError('pytest blocked by CLI regression test')

sys.meta_path.insert(0, WithoutPytest())
sys.argv = ['blueprint', '--help']
runpy.run_module('blueprint', run_name='__main__')
"""
    result = subprocess.run([sys.executable, "-I", "-c", script], capture_output=True, text=True, check=False, timeout=60)
    assert result.returncode == 0, result.stderr
    assert "usage:" in result.stdout
