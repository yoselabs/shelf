from __future__ import annotations

import json
from dataclasses import replace
from typing import TYPE_CHECKING

import pytest

from tests.test_consumer_replay import commands, consumers, fake_shelf
from tests.test_consumer_smoke import fake_consumer
from tests.test_release_check import commit, git, write
from tests.test_release_equivalence import bump, hermetic_git, repo
from tools.consumer_replay import consumer_replay as cr
from tools.consumer_replay import replay_reuse
from tools.release_blueprint import release_records

if TYPE_CHECKING:
    from pathlib import Path

__all__ = ["hermetic_git", "repo"]


def record(sha: str, consumer_commit: str) -> cr.Record:
    return {
        "sha": sha,
        "ref": "HEAD",
        "version": "1.1.0",
        "tag": "blueprint-v1.1.0",
        "green": True,
        "consumers": {"consumer": {"commit": consumer_commit, "steps": [], "flags": []}},
        "at": "",
    }


@pytest.fixture
def trial(tmp_path: Path, repo: Path) -> tuple[Path, str, str]:
    root = tmp_path / "consumers"
    root.mkdir()
    consumer = fake_consumer(root)
    before = git(repo, "rev-parse", "HEAD")
    cr.write_record(repo, record(before, git(consumer, "rev-parse", "HEAD")))
    bump(repo)
    commit(repo, "versions only")
    return root, before, git(repo, "rev-parse", "HEAD")


def test_green_trial_is_reused_after_upgrade_without_running_a_gate(repo: Path, trial: tuple[Path, str, str]) -> None:
    root, before, after = trial
    modes: list[str] = []

    def execute(mode: str) -> cr.Record:
        modes.append(mode)
        return record(after, git(root / "consumer", "rev-parse", "HEAD"))

    found = replay_reuse.run(repo, "HEAD", consumers("consumer"), root, execute)
    assert modes == ["upgrade"]
    assert found.get("reused_from") == before
    cr.write_record(repo, found)
    assert cr.record_problem(repo, after) is None


@pytest.mark.parametrize("invalid", ["missing-commit", "moved", "reused", "extra-consumer", "preview", "partial", "red"])
def test_only_original_green_trials_for_the_current_consumer_commits_are_sources(
    repo: Path, trial: tuple[Path, str, str], invalid: str, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    root, before, after = trial
    path = tmp_path / "shelf" / ".blueprint-replay" / f"{before}.json"
    data = json.loads(path.read_text())
    if invalid == "missing-commit":
        data["consumers"]["consumer"].pop("commit")
    elif invalid == "moved":
        data["consumers"]["consumer"]["commit"] = "0" * 40
    elif invalid == "reused":
        data["reused_from"] = "0" * 40
    elif invalid == "extra-consumer":
        data["consumers"]["extra"] = data["consumers"]["consumer"]
    elif invalid == "red":
        data["green"] = False
    else:
        path.unlink()
        path = tmp_path / "shelf" / ".blueprint-replay" / f"{before}.{invalid}.json"
    path.write_text(json.dumps(data))
    modes: list[str] = []

    def execute(mode: str) -> cr.Record:
        modes.append(mode)
        return record(after, git(root / "consumer", "rev-parse", "HEAD"))

    found = replay_reuse.run(repo, "HEAD", consumers("consumer"), root, execute)
    assert modes == ["trial"]
    assert "reused_from" not in found
    assert "full trial" in capsys.readouterr().out


@pytest.mark.parametrize("failure", ["quick-red", "moved-during-check", "fetch-failed"])
def test_a_failed_upgrade_or_a_consumer_that_moves_falls_back_to_a_full_trial(
    repo: Path, trial: tuple[Path, str, str], failure: str, capsys: pytest.CaptureFixture[str]
) -> None:
    root, _, after = trial
    modes: list[str] = []
    consumer = root / "consumer"
    if failure == "fetch-failed":
        git(consumer, "remote", "set-url", "origin", str(consumer / "absent"))

    def execute(mode: str) -> cr.Record:
        modes.append(mode)
        result = record(after, git(consumer, "rev-parse", "HEAD"))
        if mode == "upgrade" and failure == "quick-red":
            result["green"] = False
            result["consumers"]["consumer"]["flags"] = ["pin did not move"]
        if mode == "upgrade" and failure == "moved-during-check":
            write(consumer, "moved.txt", "new main\n")
            commit(consumer, "main moved")
            git(consumer, "push", "-q", "origin", "main")
        return result

    found = replay_reuse.run(repo, "HEAD", consumers("consumer"), root, execute)
    assert modes == (["trial"] if failure == "fetch-failed" else ["upgrade", "trial"])
    assert "reused_from" not in found
    output = capsys.readouterr().out
    assert "full trial" in output
    assert ("pin did not move" if failure == "quick-red" else "consumer") in output


def test_sources_are_discovered_in_other_worktrees(repo: Path, trial: tuple[Path, str, str], tmp_path: Path) -> None:
    root, before, after = trial
    other = tmp_path / "another-tree"
    git(repo, "worktree", "add", "--detach", str(other), before)
    destination = other / ".blueprint-replay"
    destination.mkdir()
    source = tmp_path / "shelf" / ".blueprint-replay" / f"{before}.json"
    source.rename(destination / f"{before}.json")

    def execute(mode: str) -> cr.Record:
        return record(after, git(root / "consumer", "rev-parse", "HEAD"))

    found = replay_reuse.run(repo, "HEAD", consumers("consumer"), root, execute)
    assert found.get("reused_from") == before
    assert other in release_records.worktrees(repo)


def test_upgrade_checks_apply_plan_and_pin_but_never_gate(tmp_path: Path) -> None:
    root = tmp_path / "consumers"
    root.mkdir()
    fake_consumer(root)
    result = cr.replay(
        fake_shelf(tmp_path),
        "HEAD",
        consumers("consumer"),
        root,
        replace(commands(tmp_path, "ok", check_exit=99), mode="upgrade"),
    )
    assert result["green"]
    assert [step["name"] for step in result["consumers"]["consumer"]["steps"]] == ["plan", "apply", "plan-after"]


def test_upgrade_commands_use_the_preview_verification_seam(tmp_path: Path) -> None:
    (tmp_path / "pyproject.toml").write_text('[tool.uv.workspace]\nmembers = ["packages/*"]\n')
    for name in ("blueprint", "any-knowledge"):
        (tmp_path / "packages" / name).mkdir(parents=True)
        (tmp_path / "packages" / name / "pyproject.toml").write_text("")
    candidate = cr.Candidate(tmp_path, "a" * 40, "1.0.0", "blueprint-v1.0.0")
    assert cr.real_commands(mode="upgrade").engine(candidate)[-1].endswith("preview_apply.py")


@pytest.mark.parametrize("option", ["fresh", "preview", "custom", "named", "normal"])
def test_only_a_normal_full_config_cli_run_can_reuse_a_trial(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, option: str) -> None:
    config = tmp_path / "consumers.toml"
    config.write_text('[[consumer]]\nname="a2kay"\nproject="backend"\n[[consumer]]\nname="ogy"\nproject="."\n')
    monkeypatch.setattr(cr, "CONFIG", config)
    monkeypatch.setattr(cr, "SHELF", tmp_path)

    def install_signal(number: int, callback: object) -> None:
        pass

    monkeypatch.setattr(cr.signal, "signal", install_signal)
    modes: list[str] = []
    sought: list[str] = []
    selections: list[list[str]] = []

    def execute(shelf: Path, ref: str, selected: list[cr.Consumer], root: Path, commands: cr.Commands) -> cr.Record:
        selections.append([c.name for c in selected])
        modes.append(commands.mode)
        return record("a" * 40, "b" * 40)

    def reuse(shelf: Path, ref: str, selected: list[cr.Consumer], root: Path, run: object) -> cr.Record:
        sought.append(ref)
        return record("a" * 40, "b" * 40)

    monkeypatch.setattr(cr, "replay", execute)
    monkeypatch.setattr(cr.replay_reuse, "run", reuse)
    argv = ["--ref", "chosen"]
    if option in {"fresh", "preview"}:
        argv.append(f"--{option}")
    if option == "custom":
        custom = tmp_path / "custom.toml"
        custom.write_text(config.read_text())
        argv.extend(["--config", str(custom)])
    if option == "named":
        argv.extend(["--consumer", "ogy"])
    assert cr.main(argv) == 0
    assert sought == (["chosen"] if option == "normal" else [])
    assert modes == ([] if option == "normal" else ["preview" if option == "preview" else "trial"])
    if option != "normal":
        expected = ["ogy"] if option == "named" else ["a2kay", "ogy"] if option in {"custom", "preview"} else ["a2kay"]
        assert selections == [expected]
    if option in {"custom", "named"}:
        assert (tmp_path / cr.RECORD_DIR / ("a" * 40 + ".partial.json")).is_file()


def test_real_code_changes_explain_the_full_trial(repo: Path, trial: tuple[Path, str, str], capsys: pytest.CaptureFixture[str]) -> None:
    root, _, _ = trial
    write(repo, "code.py", "x = 2\n")
    commit(repo, "real code")
    modes: list[str] = []

    def execute(mode: str) -> cr.Record:
        modes.append(mode)
        return record(git(repo, "rev-parse", "HEAD"), git(root / "consumer", "rev-parse", "HEAD"))

    replay_reuse.run(repo, "HEAD", consumers("consumer"), root, execute)
    assert modes == ["trial"]
    assert "code.py" in capsys.readouterr().out
