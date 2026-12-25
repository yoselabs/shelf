from __future__ import annotations

import subprocess
from typing import TYPE_CHECKING

import pytest
from blueprint.testing import run_cli

if TYPE_CHECKING:
    from pathlib import Path

_LOCAL_SOURCE = """\
[project]
name = "consumer"
version = "0.1.0"

[tool.uv.sources]
any-llm = { path = "../shelf/packages/any-llm", editable = true }
"""

_PINNED_SOURCE = """\
[project]
name = "consumer"
version = "0.1.0"

[tool.uv.sources]
any-llm = { git = "https://github.com/yoselabs/shelf", subdirectory = "packages/any-llm", tag = "anyllm-v0.1.0" }
"""

_UNRELATED_LOCAL = """\
[project]
name = "consumer"
version = "0.1.0"

[tool.uv.sources]
some-sibling = { path = "../some-sibling", editable = true }
"""


def _git(repo: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-C", str(repo), *args],
        check=True,
        capture_output=True,
        text=True,
    )


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    _git(tmp_path, "init", "-q")
    _git(tmp_path, "config", "user.email", "t@example.invalid")
    _git(tmp_path, "config", "user.name", "Test")
    return tmp_path


def _run(repo: Path, *flags: str) -> subprocess.CompletedProcess[str]:
    return run_cli(["gate", "guard", *flags], cwd=repo)


def _commit(repo: Path, content: str) -> None:
    (repo / "pyproject.toml").write_text(content)
    _git(repo, "add", "pyproject.toml")
    _git(repo, "commit", "-qm", "pyproject")


def test_staged_local_shelf_source_is_refused(repo: Path) -> None:
    (repo / "pyproject.toml").write_text(_LOCAL_SOURCE)
    _git(repo, "add", "pyproject.toml")

    result = _run(repo)

    assert result.returncode == 1
    assert "any-llm" in result.stderr


def test_staged_git_tag_pin_passes(repo: Path) -> None:
    (repo / "pyproject.toml").write_text(_PINNED_SOURCE)
    _git(repo, "add", "pyproject.toml")

    assert _run(repo).returncode == 0


def test_committed_local_shelf_source_is_caught_by_the_gate(repo: Path) -> None:
    _commit(repo, _LOCAL_SOURCE)

    result = _run(repo, "--committed")

    assert result.returncode == 1
    assert "any-llm" in result.stderr


def test_committed_git_tag_pin_passes_the_gate(repo: Path) -> None:
    _commit(repo, _PINNED_SOURCE)

    assert _run(repo, "--committed").returncode == 0


def test_uncommitted_override_does_not_fail_the_gate(repo: Path) -> None:
    _commit(repo, _PINNED_SOURCE)
    (repo / "pyproject.toml").write_text(_LOCAL_SOURCE)

    assert _run(repo, "--committed").returncode == 0


def test_staged_override_still_blocked_even_though_the_gate_allows_it_uncommitted(repo: Path) -> None:
    _commit(repo, _PINNED_SOURCE)
    (repo / "pyproject.toml").write_text(_LOCAL_SOURCE)
    _git(repo, "add", "pyproject.toml")

    assert _run(repo, "--committed").returncode == 0
    assert _run(repo).returncode == 1


def test_unrelated_local_sibling_dependency_is_left_alone(repo: Path) -> None:
    _commit(repo, _UNRELATED_LOCAL)

    assert _run(repo, "--committed").returncode == 0


def test_repo_with_no_commits_is_clean(repo: Path) -> None:
    assert _run(repo, "--committed").returncode == 0


def test_head_without_a_pyproject_is_clean(repo: Path) -> None:
    (repo / "README.md").write_text("no pyproject here\n")
    _git(repo, "add", "README.md")
    _git(repo, "commit", "-qm", "readme")

    assert _run(repo, "--committed").returncode == 0


def test_outside_a_git_repo_reports_could_not_check_not_success(tmp_path: Path) -> None:
    result = _run(tmp_path, "--committed")

    assert result.returncode == 2
    assert "NOT a pass" in result.stderr


def test_malformed_toml_reports_could_not_check_not_a_crash(repo: Path) -> None:
    _commit(repo, '[tool.uv.sources]\nany-llm = { git = "x" }\n\n[tool.uv.sources]\nother = { git = "y" }\n')

    result = _run(repo, "--committed")

    assert result.returncode == 2
    assert "NOT a pass" in result.stderr
    assert "Traceback" not in result.stderr
    assert "not valid TOML" in result.stderr
