"""`just integrate BRANCH...`: merge several agent branches into one integration branch, stop at a conflict, run the preflight."""

from __future__ import annotations

import subprocess
import sys
from typing import TYPE_CHECKING

import pytest

from tools.integrate import integrate

if TYPE_CHECKING:
    from pathlib import Path

_GIT = ["git", "-c", "commit.gpgsign=false"]


def git(cwd: Path, *args: str) -> str:
    return subprocess.run([*_GIT, *args], cwd=cwd, check=True, capture_output=True, text=True).stdout


def write(repo: Path, name: str, text: str) -> None:
    (repo / name).write_text(text, encoding="utf-8")
    git(repo, "add", name)
    git(repo, "commit", "-qm", f"edit {name}")


def branch_from_main(repo: Path, name: str, file: str, text: str) -> None:
    git(repo, "checkout", "-q", "-b", name, "main")
    write(repo, file, text)
    git(repo, "checkout", "-q", "main")


@pytest.fixture(autouse=True)
def _identity(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    for key in ("AUTHOR", "COMMITTER"):
        monkeypatch.setenv(f"GIT_{key}_NAME", "t")
        monkeypatch.setenv(f"GIT_{key}_EMAIL", "t@t")
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    """A clone of a bare remote, on main with one shared file, with branches a (adds a.txt) and b (adds b.txt)."""
    remote = tmp_path / "remote.git"
    work = tmp_path / "work"
    git(tmp_path, "init", "-q", "--bare", str(remote))
    git(tmp_path, "init", "-q", "-b", "main", str(work))
    write(work, "shared.txt", "base\n")
    git(work, "remote", "add", "origin", str(remote))
    git(work, "push", "-q", "origin", "main")
    branch_from_main(work, "a", "a.txt", "a\n")
    branch_from_main(work, "b", "b.txt", "b\n")
    return work


def run(repo: Path, *branches: str, preflight: str | None = None) -> int:
    probe = preflight or f"{sys.executable} -c pass"
    return integrate.main(["--repo", str(repo), "--name", "integrate/t", "--preflight", probe, *branches])


def test_clean_merges_each_commit_and_the_preflight_result_is_printed(repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(repo, "a", "b") == 0
    out = capsys.readouterr().out
    assert git(repo, "branch", "--show-current").strip() == "integrate/t"
    assert (repo / "a.txt").exists()
    assert (repo / "b.txt").exists()
    assert git(repo, "log", "--merges", "--format=%s").count("Merge branch") == 2
    assert git(repo, "status", "--porcelain") == ""
    assert "preflight: passed" in out


def test_a_conflict_stops_names_the_files_and_the_next_commands(repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    branch_from_main(repo, "c1", "shared.txt", "one\n")
    branch_from_main(repo, "c2", "shared.txt", "two\n")
    assert run(repo, "c1", "c2", "a") == 1
    out = capsys.readouterr().out
    assert "conflict merging c2" in out
    assert "shared.txt" in out
    assert "git commit --no-edit" in out
    assert "git merge --abort" in out
    assert "just integrate a" in out
    assert not (repo / "a.txt").exists()  # nothing after the conflict ran
    assert "<<<<<<<" in (repo / "shared.txt").read_text(encoding="utf-8")  # never auto-resolved
    assert "preflight" not in out


def test_resuming_on_the_integration_branch_after_the_owner_resolved(repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    branch_from_main(repo, "c1", "shared.txt", "one\n")
    branch_from_main(repo, "c2", "shared.txt", "two\n")
    assert run(repo, "c1", "c2") == 1
    (repo / "shared.txt").write_text("both\n", encoding="utf-8")
    git(repo, "add", "shared.txt")
    git(repo, "commit", "--no-edit", "-q")
    capsys.readouterr()
    assert run(repo, "a") == 0
    assert git(repo, "branch", "--show-current").strip() == "integrate/t"
    assert (repo / "a.txt").exists()
    assert "preflight: passed" in capsys.readouterr().out


def test_a_failing_preflight_is_reported_and_exits_non_zero(repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(repo, "a", preflight=f"{sys.executable} -c 'print(\"size overrun\"); raise SystemExit(3)'") == 3
    out = capsys.readouterr().out
    assert "size overrun" in out
    assert "preflight: failed (exit 3)" in out


def test_a_dirty_tree_is_refused_before_anything_moves(repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    (repo / "scratch.txt").write_text("x", encoding="utf-8")
    assert run(repo, "a") == 2
    assert "dirty" in capsys.readouterr().err
    assert git(repo, "branch", "--show-current").strip() == "main"


def test_a_detached_head_is_refused(repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    git(repo, "checkout", "-q", "--detach")
    assert run(repo, "a") == 2
    assert "detached" in capsys.readouterr().err


def test_an_unknown_branch_is_refused_before_anything_moves(repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(repo, "a", "nope") == 2
    assert "nope" in capsys.readouterr().err
    assert git(repo, "branch", "--show-current").strip() == "main"


def test_a_branch_already_in_is_skipped_and_named(repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(repo, "a") == 0
    capsys.readouterr()
    assert run(repo, "a", "b") == 0
    assert "a: already merged, skipped" in capsys.readouterr().out


def test_help_exits_zero_and_prints_usage() -> None:
    done = subprocess.run([sys.executable, "-I", "tools/integrate/integrate.py", "--help"], capture_output=True, text=True, check=False)
    assert done.returncode == 0
    assert "usage" in done.stdout
