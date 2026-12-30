from __future__ import annotations

import re
import sys
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
from blueprint.testing import run_cli

if TYPE_CHECKING:
    import subprocess

    from blueprint.testing import Repo

_LEAK = 'aws_key = "' + "AKIA" + "Z7VRSQ2WKNBTXPLM" + '"\n'
_LOCAL_SOURCE = (
    '[project]\nname = "c"\nversion = "0.1.0"\n\n[tool.uv.sources]\nany-llm = { path = "../shelf/packages/any-llm", editable = true }\n'
)
_PYPROJECT = '[project]\nname = "c"\nversion = "0.1.0"\n'


def _stage(repo: Repo, rel: str, text: str) -> None:
    repo.write(rel, text)
    repo.git("add", rel)


def _hook(repo: Repo) -> subprocess.CompletedProcess[str]:
    return run_cli(["gate", "hook"], cwd=repo.root)


def test_a_clean_staged_change_passes(repo: Repo) -> None:
    _stage(repo, "a.py", "x = 1\n")
    assert _hook(repo).returncode == 0


def test_gate_commands_start_tools_without_git_location(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    names = (
        "GIT_DIR",
        "GIT_WORK_TREE",
        "GIT_INDEX_FILE",
        "GIT_PREFIX",
        "GIT_COMMON_DIR",
        "GIT_OBJECT_DIRECTORY",
        "GIT_ALTERNATE_OBJECT_DIRECTORIES",
        "GIT_NAMESPACE",
        "GIT_IMPLICIT_WORK_TREE",
    )
    for name in names:
        monkeypatch.setenv(name, "/unused")
    probe = tmp_path / "probe.py"
    probe.write_text(f"import os\nassert not set({names!r}).intersection(os.environ)\n")
    result = run_cli(["gate", "run-tool", sys.executable, "--", str(probe)])
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.parametrize("command", [["gate", "hook"], ["gate", "guard"]])
def test_commit_checks_keep_the_alternate_staged_index(repo: Repo, monkeypatch: pytest.MonkeyPatch, command: list[str]) -> None:
    index = repo.root / ".git" / "alternate-index"
    monkeypatch.setenv("GIT_INDEX_FILE", str(index))
    _stage(repo, "pyproject.toml", _LOCAL_SOURCE)
    result = run_cli(command, cwd=repo.root)
    assert result.returncode == 1
    assert "any-llm" in result.stderr


def test_a_staged_secret_is_refused(repo: Repo) -> None:
    _stage(repo, "a.py", _LEAK)
    result = _hook(repo)
    assert result.returncode == 1
    assert "aws-access-token" in result.stderr


def test_a_staged_local_shelf_source_is_refused(repo: Repo) -> None:
    _stage(repo, "pyproject.toml", _LOCAL_SOURCE)
    result = _hook(repo)
    assert result.returncode == 1
    assert "any-llm" in result.stderr


def test_a_staged_ruff_violation_is_refused(repo: Repo) -> None:
    _stage(repo, "a.py", "import os\n")
    assert _hook(repo).returncode == 1


def test_a_staged_unformatted_file_is_refused(repo: Repo) -> None:
    _stage(repo, "a.py", "x   =   1\n")
    assert _hook(repo).returncode == 1


def test_staged_preset_drift_is_refused(repo: Repo) -> None:
    repo.write("a.py", "")
    _stage(repo, "pyproject.toml", _PYPROJECT + '\n[tool.ruff.lint]\nselect = ["E"]\nignore = ["ALL"]\n')
    result = _hook(repo)
    assert result.returncode == 1
    assert "rule-floor" in result.stderr


def test_preset_is_judged_only_when_pyproject_is_staged(repo: Repo) -> None:
    repo.write("pyproject.toml", _PYPROJECT + '\n[tool.ruff.lint]\nselect = ["E"]\nignore = ["ALL"]\n')
    _stage(repo, "a.py", "x = 1\n")
    assert _hook(repo).returncode == 0


def test_the_worst_exit_code_wins_and_every_check_still_reports(repo: Repo) -> None:
    _stage(repo, "pyproject.toml", _LOCAL_SOURCE)
    _stage(repo, "a.py", "import os\n")
    result = _hook(repo)
    assert result.returncode == 1
    assert "any-llm" in result.stderr
    assert "F401" in result.stdout + result.stderr


def test_a_git_failure_fails_the_hook_instead_of_skipping_ruff(tmp_path: Path) -> None:
    result = run_cli(["gate", "hook", "--repo", str(tmp_path)])
    assert result.returncode != 0
    assert "git diff --cached failed" in result.stderr


def test_the_rendered_hook_entry_runs_frozen() -> None:
    text = (Path(__file__).parents[1] / "src/blueprint/recipes/pre-commit-config.yaml").read_text()
    assert "entry: uv run --frozen blueprint gate hook" in text


_YES = '[[approval]]\nrule = "broad-except"\nfile = "a.py"\nreason = "agreed"\ndecided_by = "owner"\nconfirmed_on = 2026-12-10\n'
_COMMIT_CHECKS = [["gate", "hook"], ["gate", "guard"]]


@pytest.mark.parametrize("command", _COMMIT_CHECKS, ids=["one-hook", "guard-hook"])
def test_a_commit_that_adds_the_owners_yes_is_refused_until_the_chat_answer_is_recorded(repo: Repo, command: list[str]) -> None:
    _stage(repo, ".config/blueprint.toml", _YES)
    refused = run_cli(command, cwd=repo.root)
    assert refused.returncode == 1
    assert "blueprint exception yes" in refused.stderr
    _stage(repo, ".config/blueprint.toml", _YES + 'said = "yes, allow this exception"\n')
    assert run_cli(command, cwd=repo.root).returncode == 1
    listed = run_cli(["exception", "list"], cwd=repo.root)
    record = re.search(r"\b[0-9a-f]{12}\b", listed.stdout)
    assert record is not None
    accepted = run_cli(["exception", "yes", record[0], "--said", "yes, allow this exception"], cwd=repo.root)
    assert accepted.returncode == 0, accepted.stderr
    repo.git("add", ".config/blueprint.toml")
    assert run_cli(command, cwd=repo.root).returncode == 0


@pytest.mark.parametrize("command", _COMMIT_CHECKS, ids=["one-hook", "guard-hook"])
def test_a_commit_that_keeps_an_earlier_yes_passes(repo: Repo, command: list[str]) -> None:
    repo.write(".config/blueprint.toml", _YES)
    repo.commit()
    _stage(repo, "a.py", "x = 1\n")
    assert run_cli(command, cwd=repo.root).returncode == 0
