from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from tests.test_release_check import commit, git, write
from tests.test_release_equivalence import bump, hermetic_git, repo
from tests.test_release_train import Steps, shelf
from tools.consumer_replay import consumer_replay as cr
from tools.release_blueprint import release_records, suite_reuse
from tools.release_blueprint import release_train as train

if TYPE_CHECKING:
    from pathlib import Path

__all__ = ["hermetic_git", "repo", "shelf"]

CHAIN = "blueprint-v0.51.0"


def test_a_real_green_check_all_is_recorded_and_reused_for_versions_only(repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    calls: list[tuple[str, list[str]]] = []
    before = git(repo, "rev-parse", "HEAD")
    suite_reuse.run(repo, CHAIN, lambda name, argv: calls.append((name, argv)))
    assert calls == [("check-all", ["env", f"BLUEPRINT_RELEASE_CHAIN={CHAIN}", "uv", "run", "--project", "python", "just", "check-all"])]
    assert (repo / ".blueprint-replay" / f"check-all-{before}.json").is_file()
    assert release_records.records(repo, "") == []
    assert "no replay record" in (cr.record_problem(repo, before) or "")
    bump(repo)
    commit(repo, "release versions")
    calls.clear()
    suite_reuse.run(repo, CHAIN, lambda name, argv: calls.append((name, argv)))
    assert calls == [
        ("lock-check", ["uv", "lock", "--check"]),
        (
            "version-consistency",
            [
                "uv",
                "run",
                "just",
                "test",
                "tests/test_catalog_release_is_current.py",
                "tests/test_release_inventory_is_current.py",
                "tests/test_tool_versions_export.py",
            ],
        ),
    ]
    assert f"reused from {before}" in capsys.readouterr().out
    assert not (repo / ".blueprint-replay" / f"check-all-{git(repo, 'rev-parse', 'HEAD')}.json").exists()


@pytest.mark.parametrize("state", ["red", "dirty-before", "dirty-after", "commit-moved"])
def test_red_or_dirty_or_moving_check_all_never_creates_a_receipt(repo: Path, state: str) -> None:
    if state == "dirty-before":
        write(repo, "untracked", "dirty\n")

    def guard(name: str, argv: list[str]) -> None:
        assert name == "check-all"
        if state == "red":
            msg = "check-all red"
            raise RuntimeError(msg)
        if state in {"dirty-after", "commit-moved"}:
            write(repo, "untracked", "changed during check-all\n")
        if state == "commit-moved":
            commit(repo, "moved during check-all")

    if state == "red":
        with pytest.raises(RuntimeError, match="check-all red"):
            suite_reuse.run(repo, CHAIN, guard)
    else:
        suite_reuse.run(repo, CHAIN, guard)
    assert list((repo / ".blueprint-replay").glob("check-all-*.json")) == []


def test_code_changes_force_a_new_check_all(repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    suite_reuse.run(repo, CHAIN, lambda name, argv: None)
    write(repo, "code.py", "x = 2\n")
    commit(repo, "real change")
    calls: list[str] = []
    suite_reuse.run(repo, CHAIN, lambda name, argv: calls.append(name))
    assert calls == ["check-all"]
    assert "code.py" in capsys.readouterr().out


def test_check_all_receipts_in_other_worktrees_are_reused(repo: Path, tmp_path: Path) -> None:
    suite_reuse.run(repo, CHAIN, lambda name, argv: None)
    before = git(repo, "rev-parse", "HEAD")
    other = tmp_path / "other"
    git(repo, "worktree", "add", "--detach", str(other), before)
    target = other / ".blueprint-replay"
    target.mkdir()
    source = tmp_path / "shelf" / ".blueprint-replay" / f"check-all-{before}.json"
    source.rename(target / f"check-all-{before}.json")
    calls: list[str] = []
    suite_reuse.run(repo, CHAIN, lambda name, argv: calls.append(name))
    assert calls == ["lock-check", "version-consistency"]


def test_reused_check_all_still_stops_on_a_failed_cheap_check(repo: Path) -> None:
    suite_reuse.run(repo, CHAIN, lambda name, argv: None)
    bump(repo)
    commit(repo, "version")

    def guard(name: str, argv: list[str]) -> None:
        assert name == "lock-check"
        msg = "lock stale"
        raise RuntimeError(msg)

    with pytest.raises(RuntimeError, match="lock stale"):
        suite_reuse.run(repo, CHAIN, guard)
    assert len(list((repo / ".blueprint-replay").glob("check-all-*.json"))) == 1


def test_release_train_wires_the_reusable_guard_and_never_records_a_red(shelf: Path) -> None:
    steps = Steps("check-all")
    assert train.main(["0.26.1", "--repo", str(shelf)], run=steps) == 1
    assert steps.ran == ["corpus-diff", "consumer-smoke", "check-all"]
    assert list((shelf / ".blueprint-replay").glob("check-all-*.json")) == []
