from __future__ import annotations

import fcntl
import json
import os
from dataclasses import replace
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

from tests.consumer_replay_fixtures import isolate_replay_scratch
from tests.test_consumer_replay import commands, consumers, fake_shelf, run_git
from tests.test_consumer_smoke import fake_consumer
from tools.consumer_replay import consumer_replay as cr

_replay_scratch = pytest.fixture(autouse=True)(isolate_replay_scratch)

if TYPE_CHECKING:
    from collections.abc import Sequence


def setup_trial(tmp_path: Path) -> tuple[Path, Path, cr.Commands]:
    root = tmp_path / "root"
    root.mkdir()
    fake_consumer(tmp_path).rename(root / "consumer")
    return fake_shelf(tmp_path), root, commands(tmp_path, "ok")


def steps(record: cr.Record) -> list[object]:
    return [step["name"] for step in record["consumers"]["consumer"]["steps"]]


def kept_tree(root: Path) -> Path:
    paths = run_git(root / "consumer", "worktree", "list", "--porcelain").splitlines()
    return Path([line.removeprefix("worktree ") for line in paths if line.startswith("worktree ")][-1])


def test_rerun_keeps_registered_upgrade_and_retries_only_check_after_a_red_check(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    shelf, root, wired = setup_trial(tmp_path)
    red = replace(wired, check=("false",))
    assert cr.replay(shelf, "HEAD", consumers("consumer"), root, red)["green"] is False
    tree = kept_tree(root)
    assert tree != root / "consumer"
    assert tree.is_relative_to(Path(os.environ["SHELF_REPLAY_SCRATCH"]))
    assert not any(parent.name.startswith("r-") for parent in tree.parents)
    again = cr.replay(shelf, "HEAD", consumers("consumer"), root, red)
    assert steps(again) == ["plan", "check"]
    assert again["consumers"]["consumer"].get("upgrade_reused") is True
    assert "upgrade reused" in capsys.readouterr().out
    assert kept_tree(root) == tree


@pytest.mark.parametrize("mode", ["preview", "upgrade"])
def test_other_modes_never_read_or_replace_kept_upgrade(tmp_path: Path, mode: str) -> None:
    shelf, root, wired = setup_trial(tmp_path)
    cr.replay(shelf, "HEAD", consumers("consumer"), root, wired)
    tree = kept_tree(root)
    marker = tree.parent / "valid.json"
    before = marker.read_bytes()
    cr.replay(shelf, "HEAD", consumers("consumer"), root, replace(wired, mode=mode))
    assert marker.read_bytes() == before
    assert tree.exists()
    assert steps(cr.replay(shelf, "HEAD", consumers("consumer"), root, wired)) == ["plan", "check"]


@pytest.mark.parametrize(
    "damage",
    ["sha", "version", "tag", "tag_commit", "consumer_commit", "tooling", "content", "partial", "missing", "tree", "untracked", "consumer"],
)
def test_mismatched_or_incomplete_evidence_rebuilds(tmp_path: Path, damage: str) -> None:
    shelf, root, wired = setup_trial(tmp_path)
    cr.replay(shelf, "HEAD", consumers("consumer"), root, wired)
    tree = kept_tree(root)
    marker = tree.parent / "valid.json"
    if damage == "missing":
        marker.unlink()
    elif damage == "partial":
        marker.write_text('{"sha":')
    elif damage in {"tree", "untracked"}:
        (tree / ("backend/pyproject.toml" if damage == "tree" else "extra")).write_text("changed")
    elif damage == "consumer":
        repo = root / "consumer"
        run_git(repo, "commit", "--allow-empty", "-m", "new main")
        run_git(repo, "push", "origin", "HEAD:main")
    else:
        data = json.loads(marker.read_text())
        data[damage] = "different"
        marker.write_text(json.dumps(data))
    assert steps(cr.replay(shelf, "HEAD", consumers("consumer"), root, wired)) == ["plan", "apply", "plan-after", "check"]


@pytest.mark.parametrize("mode", ["stuck", "crash"])
def test_reused_tree_with_nonempty_or_failing_plan_is_rebuilt_before_apply(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, mode: str
) -> None:
    shelf, root, wired = setup_trial(tmp_path)
    cr.replay(shelf, "HEAD", consumers("consumer"), root, wired)
    changed = commands(tmp_path, mode)
    execute = cr.run_step
    seen: list[bool] = []

    def observe(name: str, argv: list[str], tree: Path, env: dict[str, str], kept: cr.Kept) -> tuple[dict[str, object], str]:
        if name == "plan":
            seen.append((tree / ".replay-state").exists())
        return execute(name, argv, tree, env, kept)

    monkeypatch.setattr(cr, "run_step", observe)
    result = cr.replay(shelf, "HEAD", consumers("consumer"), root, changed)
    assert seen == [True, False]
    assert not result["consumers"]["consumer"].get("upgrade_reused")
    if mode == "stuck":
        assert steps(result) == ["plan", "apply", "plan-after", "check"]
        assert result["consumers"]["consumer"]["steps"][0]["exit"] == 0
    else:
        assert steps(result) == ["plan"]


@pytest.mark.parametrize("mode", ["apply-fails", "stuck", "pin-stays"])
def test_unsuccessful_upgrade_is_not_kept(tmp_path: Path, mode: str) -> None:
    shelf, root, _ = setup_trial(tmp_path)
    cr.replay(shelf, "HEAD", consumers("consumer"), root, commands(tmp_path, mode))
    assert kept_tree(root) == root / "consumer"


@pytest.mark.parametrize("exit_code", [124, 130])
def test_stopped_check_invalidates_successful_upgrade(tmp_path: Path, exit_code: int) -> None:
    shelf, root, _ = setup_trial(tmp_path)
    cr.replay(shelf, "HEAD", consumers("consumer"), root, commands(tmp_path, "ok", exit_code))
    assert kept_tree(root) == root / "consumer"


def test_busy_kept_slot_falls_back_to_throwaway_and_fresh_replaces_upgrade(tmp_path: Path) -> None:
    shelf, root, wired = setup_trial(tmp_path)
    cr.replay(shelf, "HEAD", consumers("consumer"), root, wired)
    tree = kept_tree(root)
    marker = tree.parent / "valid.json"
    before = marker.read_bytes()
    with (tree.parent / ".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        assert steps(cr.replay(shelf, "HEAD", consumers("consumer"), root, wired)) == ["plan", "apply", "plan-after", "check"]
        assert marker.read_bytes() == before
    assert steps(cr.replay(shelf, "HEAD", consumers("consumer"), root, replace(wired, fresh=True))) == [
        "plan",
        "apply",
        "plan-after",
        "check",
    ]


def test_declared_commit_uses_candidate_author_and_committer_dates(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    shelf = fake_shelf(tmp_path)
    run_git(shelf, "tag", "blueprint-v0.50.0")
    monkeypatch.setenv("GIT_AUTHOR_DATE", "2001-01-01T12:00:00+01:00")
    monkeypatch.setenv("GIT_COMMITTER_DATE", "2002-02-02T13:00:00+02:00")
    run_git(shelf, "commit", "--allow-empty", "-m", "candidate")
    with cr.candidate(shelf, "HEAD", tmp_path / "first") as first:
        dates = run_git(first.path, "show", "-s", "--format=%aI%n%cI", "HEAD")
        commit = run_git(first.path, "rev-parse", "HEAD")
    with cr.candidate(shelf, "HEAD", tmp_path / "second") as second:
        assert run_git(second.path, "rev-parse", "HEAD") == commit
    assert dates == run_git(shelf, "show", "-s", "--format=%aI%n%cI", "HEAD")


@pytest.mark.parametrize("step_name", ["plan", "apply", "plan-after", "check"])
@pytest.mark.parametrize("unsafe", ["timeout", "stopped", "survivors"])
def test_any_unsafe_step_prevents_retention(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, step_name: str, unsafe: str) -> None:
    shelf, root, wired = setup_trial(tmp_path)
    execute = cr.run_step

    def interrupt(name: str, argv: list[str], tree: Path, env: dict[str, str], kept: cr.Kept) -> tuple[dict[str, object], str]:
        step, out = execute(name, argv, tree, env, kept)
        if name == step_name:
            if unsafe == "survivors":
                step["survivors"] = True
            else:
                step["exit"] = 124 if unsafe == "timeout" else 130
        return step, out

    monkeypatch.setattr(cr, "run_step", interrupt)
    cr.replay(shelf, "HEAD", consumers("consumer"), root, wired)
    assert kept_tree(root) == root / "consumer"


def test_marker_is_absent_during_use_and_config_change_invalidates_it(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    shelf, root, wired = setup_trial(tmp_path)
    config = tmp_path / "config.toml"
    config.write_text("first")
    wired = replace(wired, config=config)
    cr.replay(shelf, "HEAD", consumers("consumer"), root, wired)
    marker = kept_tree(root).parent / "valid.json"
    execute = cr.run_step

    def observe(name: str, argv: list[str], tree: Path, env: dict[str, str], kept: cr.Kept) -> tuple[dict[str, object], str]:
        assert not marker.exists()
        return execute(name, argv, tree, env, kept)

    monkeypatch.setattr(cr, "run_step", observe)
    assert steps(cr.replay(shelf, "HEAD", consumers("consumer"), root, wired)) == ["plan", "check"]
    config.write_text("changed")
    assert steps(cr.replay(shelf, "HEAD", consumers("consumer"), root, wired)) == ["plan", "apply", "plan-after", "check"]


def test_survivors_reported_by_the_process_runner_prevent_retention(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    shelf, root, wired = setup_trial(tmp_path)
    run = cr.run_limited

    def survivors(argv: Sequence[str], tree: Path, env: dict[str, str], limit: cr.Limit) -> tuple[int, str]:
        code, out = run(argv, tree, env, limit)
        if argv == wired.check:
            out += "\nprocesses left running after the stop: 999"
        return code, out

    monkeypatch.setattr(cr, "run_limited", survivors)
    result = cr.replay(shelf, "HEAD", consumers("consumer"), root, wired)
    assert result["consumers"]["consumer"]["steps"][-1].get("survivors") is True
    assert kept_tree(root) == root / "consumer"


def test_marker_is_published_by_atomic_replace_after_hashing_without_changing_the_tree_index(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    shelf, root, wired = setup_trial(tmp_path)
    replace_path = Path.replace
    published: list[Path] = []

    def publish(source: Path, target: Path) -> Path:
        assert target.name == "valid.json"
        assert source.parent == target.parent
        assert source != target
        assert not target.exists()
        data = json.loads(source.read_text(encoding="utf-8"))
        assert set(data) == {"sha", "version", "tag", "tag_commit", "consumer_commit", "consumer_repo", "tooling", "content"}
        tree = target.parent / "tree"
        assert (tree / ".replay-state").read_text(encoding="utf-8") == "applied"
        assert run_git(tree, "diff", "--cached", "--name-only") == ""
        assert run_git(tree, "diff", "--name-only") == "backend/pyproject.toml"
        published.append(target)
        return replace_path(source, target)

    monkeypatch.setattr(Path, "replace", publish)
    assert cr.replay(shelf, "HEAD", consumers("consumer"), root, wired)["green"] is True
    assert len(published) == 1


def test_changed_trial_tooling_rebuilds_the_upgrade(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    shelf, root, wired = setup_trial(tmp_path)
    source = tmp_path / "tools" / "consumer_replay" / "replay_kept.py"
    source.parent.mkdir(parents=True)
    source.write_text("first")
    monkeypatch.setattr(cr.replay_kept, "__file__", str(source))
    cr.replay(shelf, "HEAD", consumers("consumer"), root, wired)
    source.write_text("changed")
    assert steps(cr.replay(shelf, "HEAD", consumers("consumer"), root, wired)) == ["plan", "apply", "plan-after", "check"]


@pytest.mark.parametrize("unsafe", [124, 130, "survivors"])
def test_stopped_reuse_probe_cannot_be_forgotten_after_rebuilding(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, unsafe: int | str
) -> None:
    shelf, root, wired = setup_trial(tmp_path)
    cr.replay(shelf, "HEAD", consumers("consumer"), root, wired)
    execute = cr.run_step
    first = True

    def interrupt(name: str, argv: Sequence[str], tree: Path, env: dict[str, str], kept: cr.Kept) -> tuple[dict[str, object], str]:
        nonlocal first
        step, out = execute(name, argv, tree, env, kept)
        if first:
            first = False
            if unsafe == "survivors":
                step["survivors"] = True
                out = "State: stale\nDigest: d1"
            else:
                step["exit"] = unsafe
        return step, out

    monkeypatch.setattr(cr, "run_step", interrupt)
    cr.replay(shelf, "HEAD", consumers("consumer"), root, wired)
    assert kept_tree(root) == root / "consumer"
