from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
ZERO = "0" * 40


def _git(repo: Path, *args: str) -> str:
    env = {**os.environ, "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@x.invalid"}
    env |= {"GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@x.invalid"}
    return subprocess.run(["git", *args], cwd=repo, env=env, capture_output=True, text=True, check=True).stdout.strip()


def _release(repo: Path, version: str) -> None:
    (repo / "packages" / "pkg").mkdir(parents=True, exist_ok=True)
    (repo / "pyproject.toml").write_text('[tool.uv.workspace]\nmembers = ["packages/*"]\n')
    (repo / "packages" / "pkg" / "pyproject.toml").write_text(f'[project]\nname = "pkg"\nversion = "{version}"\n', encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", f"release {version}")


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    work = tmp_path / "work"
    work.mkdir()
    _git(work, "init", "-q", "-b", "main")
    for tool in ("tag_check", "exemption"):
        shutil.copytree(ROOT / "tools" / tool, work / "tools" / tool, ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copytree(ROOT / "tools/workspace", work / "tools/workspace", ignore=shutil.ignore_patterns("__pycache__"))
    _release(work, "0.1.0")
    return work


def _push(repo: Path, tmp_path: Path, lines: str = "", env: dict[str, str] | None = None) -> tuple[int, bool, str]:
    marker = tmp_path / "gate-ran"
    marker.unlink(missing_ok=True)
    gate = tmp_path / "gate.sh"
    gate.write_text(f'#!/bin/sh\ntouch "{marker}"\n')
    gate.chmod(0o755)
    base = {k: v for k, v in os.environ.items() if not k.startswith(("PRE_COMMIT", "GATE_"))}
    run = subprocess.run(
        [sys.executable, "-m", "gate_runner", "pre-push", "--repo", str(repo), "--gate", "check", "--", str(gate)],
        cwd=repo,
        input=lines,
        env={**base, "GATE_LOG_ROOT": str(tmp_path / "logs"), **(env or {})},
        capture_output=True,
        text=True,
        check=False,
    )
    return run.returncode, marker.exists(), run.stderr


def _line(local: str, sha: str, remote: str) -> str:
    return f"{local} {sha} {remote} {ZERO}\n"


def test_a_tag_only_push_skips_the_gate_and_checks_the_tag(repo: Path, tmp_path: Path) -> None:
    sha = _git(repo, "rev-parse", "HEAD")
    _git(repo, "tag", "-a", "-m", "r", "pkg-v0.1.0")
    code, ran, err = _push(repo, tmp_path, _line("refs/tags/pkg-v0.1.0", sha, "refs/tags/pkg-v0.1.0"))
    assert (code, ran) == (0, False)
    assert "tag-only push (pkg-v0.1.0)" in err


@pytest.mark.parametrize("moved", [False, True])
def test_a_tag_whose_commit_declares_another_version_is_refused(repo: Path, tmp_path: Path, *, moved: bool) -> None:
    if moved:
        (repo / "python").mkdir()
        (repo / "tools").rename(repo / "python" / "tools")
    _git(repo, "tag", "-a", "-m", "r", "pkg-v0.2.0")
    sha = _git(repo, "rev-parse", "HEAD")
    code, ran, err = _push(repo, tmp_path, _line("refs/tags/pkg-v0.2.0", sha, "refs/tags/pkg-v0.2.0"))
    assert (code, ran) == (1, False)
    assert "pkg-v0.2.0 points at a commit that declares 0.1.0" in err


def test_a_branch_push_runs_the_gate(repo: Path, tmp_path: Path) -> None:
    sha = _git(repo, "rev-parse", "HEAD")
    assert _push(repo, tmp_path, _line("refs/heads/main", sha, "refs/heads/main"))[:2] == (0, True)


def test_a_push_of_a_branch_and_a_tag_runs_the_gate(repo: Path, tmp_path: Path) -> None:
    sha = _git(repo, "rev-parse", "HEAD")
    lines = _line("refs/heads/main", sha, "refs/heads/main") + _line("refs/tags/pkg-v0.1.0", sha, "refs/tags/pkg-v0.1.0")
    assert _push(repo, tmp_path, lines)[:2] == (0, True)


def test_a_tag_deletion_checks_no_code(repo: Path, tmp_path: Path) -> None:
    assert _push(repo, tmp_path, _line("(delete)", ZERO, "refs/tags/pkg-v0.1.0"))[:2] == (0, False)


def test_a_hook_runner_that_names_one_tag_ref_in_the_environment_skips_the_gate(repo: Path, tmp_path: Path) -> None:
    _git(repo, "tag", "-a", "-m", "r", "pkg-v0.1.0")
    env = {"PRE_COMMIT_LOCAL_BRANCH": "refs/tags/pkg-v0.1.0", "PRE_COMMIT_REMOTE_BRANCH": "refs/tags/pkg-v0.1.0"}
    assert _push(repo, tmp_path, env=env)[:2] == (0, False)


def test_a_hook_runner_that_names_a_branch_runs_the_gate(repo: Path, tmp_path: Path) -> None:
    env = {"PRE_COMMIT_LOCAL_BRANCH": "refs/heads/main", "PRE_COMMIT_REMOTE_BRANCH": "refs/heads/main"}
    assert _push(repo, tmp_path, env=env)[:2] == (0, True)


def test_a_push_nothing_describes_runs_the_gate(repo: Path, tmp_path: Path) -> None:
    assert _push(repo, tmp_path)[:2] == (0, True)
