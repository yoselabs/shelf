from __future__ import annotations

import itertools
import os
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace
from typing import TYPE_CHECKING

import pytest
from blueprint.concerns.gate import gate_clone
from blueprint.model import Verdict
from blueprint.scratch_root import OWNER, SNAPSHOT_PREFIX, UNOWNED_AFTER, scratch_root
from python.blueprint.tests.gate_support import verdict_of

if TYPE_CHECKING:
    from blueprint.testing import Repo


def _seen(repo: Repo) -> object:
    seen = repo.bin_dir / "passes.log"
    repo.env["SEEN"] = str(seen)
    return seen


def test_an_over_budget_head_clone_does_not_start_a_second_pass(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> None:
    ticks = itertools.count(step=1000)
    monkeypatch.setattr(gate_clone, "time", SimpleNamespace(monotonic=lambda: float(next(ticks))))
    repo.write("justfile", 'check:\n\techo run >> "$SEEN"\n')
    repo.write(".config/blueprint.toml", "[settings]\nclean-clone-seconds = 60\n")
    repo.commit()
    repo.write("notes.txt", "uncommitted")
    seen = _seen(repo)
    verdict, evidence = verdict_of(repo, "gate.clean-clone", audit=True)
    assert verdict is Verdict.FAILING
    assert "budget 60s" in evidence
    assert seen.read_text().split() == ["run"]  # type: ignore[attr-defined]


def test_apply_verification_checks_the_working_tree_once_and_never_head(repo: Repo) -> None:
    repo.write("justfile", 'check:\n\ttest -f generated.txt && echo working >> "$SEEN" || { echo head >> "$SEEN"; exit 1; }\n')
    repo.write(".config/blueprint.toml", "[settings]\nclean-clone-seconds = 60\n")
    repo.commit()
    repo.write("generated.txt", "what apply wrote")
    seen = _seen(repo)
    repo.env[gate_clone.TREE_ENV] = gate_clone.WORKING_TREE
    verdict, evidence = verdict_of(repo, "gate.clean-clone", audit=True)
    assert seen.read_text().split() == ["working"]  # type: ignore[attr-defined]
    assert verdict is Verdict.PASSING
    assert "working tree snapshot stages:" in evidence


def test_apply_verification_fails_when_the_working_tree_gate_is_red(repo: Repo) -> None:
    repo.write("justfile", "check:\n\tfalse\n")
    repo.commit()
    repo.write("notes.txt", "uncommitted")
    repo.env[gate_clone.TREE_ENV] = gate_clone.WORKING_TREE
    verdict, evidence = verdict_of(repo, "gate.clean-clone", audit=True)
    assert verdict is Verdict.FAILING
    assert "fresh clone" in evidence


@pytest.mark.parametrize("working", [False, True])
def test_verification_preserves_head_and_history_with_dirty_files(repo: Repo, *, working: bool) -> None:
    repo.write("old.txt", "old\n")
    repo.commit()
    head = repo.git("rev-parse", "HEAD")
    repo.write(
        "justfile",
        f"check:\n\ttest $(git rev-list --count HEAD) -eq 2\n\ttest $(git rev-parse HEAD~1) = {head}\n"
        "\ttest -f generated.txt\n\tgit show :generated.txt\n\ttest ! -f old.txt\n",
    )
    repo.write(".config/blueprint.toml", "[settings]\nclean-clone-seconds = 60\n")
    repo.commit()
    repo.write("generated.txt", "generated\n")
    (repo.root / "old.txt").unlink()
    if working:
        repo.env[gate_clone.TREE_ENV] = gate_clone.WORKING_TREE
    verdict, evidence = verdict_of(repo, "gate.clean-clone", audit=True)
    assert verdict is (Verdict.PASSING if working else Verdict.NOT_CHECKED), evidence
    if not working:
        assert "commit to verify" in evidence


def test_a_failing_steps_log_is_kept_under_the_repos_git_dir_not_in_the_deleted_snapshot(repo: Repo) -> None:
    repo.write(
        "justfile",
        'check:\n\tmkdir -p "$GATE_LOG_ROOT/run" && echo red > "$GATE_LOG_ROOT/run/lint.log"; echo "$GATE_LOG_ROOT" > "$SEEN"; false\n',
    )
    repo.commit()
    seen = _seen(repo)
    repo.env[gate_clone.TREE_ENV] = gate_clone.WORKING_TREE
    verdict, _ = verdict_of(repo, "gate.clean-clone", audit=True)
    assert verdict is Verdict.FAILING
    root = Path(seen.read_text().strip())  # type: ignore[attr-defined]
    assert (repo.root / ".git") in root.parents
    assert (root / "run" / "lint.log").read_text() == "red\n"


def test_the_working_tree_copy_keeps_symlinks_as_symlinks(repo: Repo) -> None:
    repo.write("data/entries/one.yml", "a: 1\n")
    (repo.root / "src").mkdir()
    (repo.root / "src" / "folder").symlink_to("../data/entries")
    (repo.root / "src" / "file.yml").symlink_to("../data/entries/one.yml")
    repo.write("justfile", "check:\n\ttest -L src/folder && test -f src/folder/one.yml && test -L src/file.yml\n")
    repo.write(".config/blueprint.toml", "[settings]\nclean-clone-seconds = 60\n")
    repo.commit()
    repo.env[gate_clone.TREE_ENV] = gate_clone.WORKING_TREE
    verdict, evidence = verdict_of(repo, "gate.clean-clone", audit=True)
    assert verdict is Verdict.PASSING, evidence


@pytest.fixture
def temp(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    return tmp_path


def _left_behind(temp: Path, name: str, *, age: float = 0, owned: bool = False) -> Path:
    folder = temp / name
    folder.mkdir()
    if owned:
        (temp / f"{name}{OWNER}").touch()
    then = time.time() - age
    os.utime(folder, (then, then))
    return folder


def test_the_next_run_removes_what_a_killed_run_left(temp: Path) -> None:
    killed = _left_behind(temp, "blueprint-gate-killed", owned=True)
    old = _left_behind(temp, f"{SNAPSHOT_PREFIX}old", age=UNOWNED_AFTER + 60)
    with scratch_root():
        assert not killed.exists()
        assert not old.exists()


def test_a_live_run_and_a_recent_unmarked_folder_are_left_alone(temp: Path) -> None:
    recent = _left_behind(temp, "blueprint-gate-recent")
    other = _left_behind(temp, "somebody-else", age=UNOWNED_AFTER + 60)
    with scratch_root() as live, scratch_root():
        assert not list(Path(live).iterdir())
        assert recent.is_dir()
        assert other.is_dir()
    assert not Path(live).exists()
    assert not list(temp.glob(f"blueprint-*{OWNER}"))


def test_a_run_that_is_ending_survives_another_runs_cleanup(temp: Path) -> None:
    close = os.close
    swept: list[bool] = []

    def close_then_another_run_starts(descriptor: int) -> None:
        close(descriptor)
        if not swept:
            swept.append(True)
            with scratch_root():
                pass

    with pytest.MonkeyPatch.context() as patch, scratch_root() as own:
        patch.setattr(os, "close", close_then_another_run_starts)

    assert swept
    assert not Path(own).exists()
