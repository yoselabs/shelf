from __future__ import annotations

import re
import subprocess
import sys
from typing import TYPE_CHECKING

import pytest

from tools.worktrees import worktrees

if TYPE_CHECKING:
    from pathlib import Path

_GIT = ["git", "-c", "commit.gpgsign=false"]
_IDLE = "import sys; sys.stdin.read()"


def git(cwd: Path, *args: str) -> str:
    return subprocess.run([*_GIT, *args], cwd=cwd, check=True, capture_output=True, text=True).stdout


@pytest.fixture(autouse=True)
def _identity(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    for key in ("AUTHOR", "COMMITTER"):
        monkeypatch.setenv(f"GIT_{key}_NAME", "t")
        monkeypatch.setenv(f"GIT_{key}_EMAIL", "t@t")
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")


class Farm:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.main = root / "main"
        remote = root / "remote.git"
        git(root, "init", "-q", "--bare", str(remote))
        git(root, "init", "-q", "-b", "main", str(self.main))
        self.commit(self.main, "base.txt")
        git(self.main, "remote", "add", "origin", str(remote))
        git(self.main, "push", "-q", "-u", "origin", "main")

    def commit(self, where: Path, name: str) -> None:
        (where / name).write_text(name, encoding="utf-8")
        git(where, "add", name)
        git(where, "commit", "-qm", name)

    def worktree(self, branch: str, *, merged: bool) -> Path:
        path = self.root / "wt" / branch
        git(self.main, "worktree", "add", "-q", "-b", branch, str(path), "origin/main")
        self.commit(path, f"{branch}.txt")
        if merged:
            git(path, "push", "-q", "origin", f"{branch}:main")
            git(self.main, "fetch", "-q", "origin")
        return path


@pytest.fixture
def farm(tmp_path: Path) -> Farm:
    return Farm(tmp_path)


def survey(farm: Farm, here: Path | None = None, *extra: str) -> int:
    return worktrees.main(["--repo", str(here or farm.main), "--min-age-days", "0", *extra])


def plan_digest(out: str) -> str:
    found = re.search(r"approve with: .*--approve (\w+)", out)
    assert found, out
    return found.group(1)


def test_the_list_says_branch_merged_clean_use_and_age_for_each_worktree(farm: Farm, capsys: pytest.CaptureFixture[str]) -> None:
    farm.worktree("done", merged=True)
    farm.worktree("wip", merged=False)
    assert survey(farm) == 0
    out = capsys.readouterr().out
    done = next(line for line in out.splitlines() if "done" in line)
    wip = next(line for line in out.splitlines() if "wip" in line)
    assert "merged=yes" in done
    assert "clean=yes" in done
    assert "in-use=no" in done
    assert "age=" in done
    assert "merged=no" in wip
    assert "main" in out


def test_prune_without_the_digest_lists_and_removes_nothing(farm: Farm, capsys: pytest.CaptureFixture[str]) -> None:
    path = farm.worktree("done", merged=True)
    assert survey(farm, None, "prune") == 0
    out = capsys.readouterr().out
    assert "done" in out
    assert re.search(r"approve with: .*--approve \w+", out)
    assert path.exists()


def test_a_wrong_digest_removes_nothing_and_gives_the_current_one(farm: Farm, capsys: pytest.CaptureFixture[str]) -> None:
    path = farm.worktree("done", merged=True)
    assert survey(farm, None, "prune", "--approve", "deadbeef") == 1
    assert "digest" in capsys.readouterr().err
    assert path.exists()


def test_the_approved_digest_removes_merged_clean_unused_worktrees_and_their_branch(farm: Farm, capsys: pytest.CaptureFixture[str]) -> None:
    path = farm.worktree("done", merged=True)
    survey(farm, None, "prune")
    digest = plan_digest(capsys.readouterr().out)
    assert survey(farm, None, "prune", "--approve", digest) == 0
    assert not path.exists()
    assert "done" not in git(farm.main, "branch", "--list")
    assert farm.main.exists()


def test_dirty_unmerged_and_in_use_worktrees_are_skipped(farm: Farm, capsys: pytest.CaptureFixture[str]) -> None:
    dirty = farm.worktree("dirty", merged=True)
    (dirty / "scratch.txt").write_text("x", encoding="utf-8")
    unmerged = farm.worktree("wip", merged=False)
    busy = farm.worktree("busy", merged=True)
    gone = farm.worktree("gone", merged=True)
    with subprocess.Popen([sys.executable, "-c", _IDLE], cwd=busy, stdin=subprocess.PIPE, text=True) as child:
        try:
            survey(farm, None, "prune")
            digest = plan_digest(capsys.readouterr().out)
            assert survey(farm, None, "prune", "--approve", digest) == 0
        finally:
            child.communicate("", timeout=30)
    assert not gone.exists()
    assert dirty.exists()
    assert unmerged.exists()
    assert busy.exists()
    assert "in-use=yes" in survey_out(farm, capsys)


def survey_out(farm: Farm, capsys: pytest.CaptureFixture[str]) -> str:
    busy = farm.root / "wt" / "busy"
    with subprocess.Popen([sys.executable, "-c", _IDLE], cwd=busy, stdin=subprocess.PIPE, text=True) as child:
        try:
            capsys.readouterr()
            survey(farm)
            return next(line for line in capsys.readouterr().out.splitlines() if "busy" in line)
        finally:
            child.communicate("", timeout=30)


def test_the_main_checkout_and_the_current_worktree_are_never_removed(farm: Farm, capsys: pytest.CaptureFixture[str]) -> None:
    here = farm.worktree("done", merged=True)
    other = farm.worktree("other", merged=True)
    assert survey(farm, here, "prune") == 0
    digest = plan_digest(capsys.readouterr().out)
    assert survey(farm, here, "prune", "--approve", digest) == 0
    assert here.exists()
    assert farm.main.exists()
    assert not other.exists()


def test_a_digest_goes_stale_when_the_worktrees_change(farm: Farm, capsys: pytest.CaptureFixture[str]) -> None:
    farm.worktree("one", merged=True)
    survey(farm, None, "prune")
    digest = plan_digest(capsys.readouterr().out)
    farm.worktree("two", merged=True)
    assert survey(farm, None, "prune", "--approve", digest) == 1
    assert (farm.root / "wt" / "one").exists()


def test_a_worktree_younger_than_the_minimum_age_is_kept(farm: Farm, capsys: pytest.CaptureFixture[str]) -> None:
    path = farm.worktree("fresh", merged=True)
    assert worktrees.main(["--repo", str(farm.main), "--min-age-days", "1", "prune"]) == 0
    assert "approve with" not in capsys.readouterr().out
    assert path.exists()


def test_help_exits_zero_and_prints_usage() -> None:
    done = subprocess.run([sys.executable, "-I", "tools/worktrees/worktrees.py", "--help"], capture_output=True, text=True, check=False)
    assert done.returncode == 0
    assert "usage" in done.stdout


def test_without_lsof_the_working_folders_come_from_proc_and_without_both_nothing_is_known(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    proc = tmp_path / "proc"
    (proc / "41").mkdir(parents=True)
    (proc / "41" / "cwd").symlink_to(tmp_path)
    (proc / "42").mkdir()
    monkeypatch.setenv("PATH", str(tmp_path / "no-tools"))
    monkeypatch.setattr(worktrees, "PROC", proc)
    assert worktrees.process_cwds() == [tmp_path]
    monkeypatch.setattr(worktrees, "PROC", tmp_path / "no-proc")
    assert worktrees.process_cwds() is None
