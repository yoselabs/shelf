"""The hardened environment: config appended after the caller's, identity and ceiling only when asked, the push bar replaces."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from git_porcelain import HARDENED, PUSH_REFUSED, GitUnavailable, Identity, RealRepo, appended_config, hardened_env, push_barred_env
from git_porcelain.testing import apply_hermetic_env, git


def test_config_goes_after_the_entries_the_caller_already_has() -> None:
    env = hardened_env({"GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "user.name", "GIT_CONFIG_VALUE_0": "x"})
    assert env["GIT_CONFIG_COUNT"] == str(1 + len(HARDENED))
    assert (env["GIT_CONFIG_KEY_1"], env["GIT_CONFIG_VALUE_1"]) == HARDENED[0]
    assert "GIT_CONFIG_KEY_0" not in env  # the caller's own entry stays in the caller's environment
    assert all(k.startswith(("GIT_CONFIG_KEY_", "GIT_CONFIG_VALUE_", "GIT_CONFIG_COUNT")) for k in env)


@pytest.mark.parametrize("count", ["x", "-1", "1.5", "٣"])
def test_a_malformed_count_raises_instead_of_guessing(count: str) -> None:
    with pytest.raises(ValueError, match="GIT_CONFIG_COUNT"):
        appended_config({"GIT_CONFIG_COUNT": count}, HARDENED)


def test_identity_and_ceiling_are_added_only_when_given_and_an_ambient_ceiling_is_kept() -> None:
    assert not {"GIT_AUTHOR_NAME", "GIT_CEILING_DIRECTORIES"} & hardened_env({}).keys()
    env = hardened_env({"GIT_CEILING_DIRECTORIES": "/keep"}, identity=Identity("bot", "bot@localhost"), ceiling=Path("/slots"))
    assert env["GIT_CEILING_DIRECTORIES"] == os.pathsep.join(["/slots", "/keep"])
    assert (env["GIT_AUTHOR_NAME"], env["GIT_COMMITTER_EMAIL"]) == ("bot", "bot@localhost")


def test_a_repository_run_hardened_commits_as_the_driver_and_runs_no_hook(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    apply_hermetic_env(monkeypatch, home=tmp_path / "home", config={})
    hook = tmp_path / "hooks" / "pre-commit"
    hook.parent.mkdir()
    hook.write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
    hook.chmod(0o755)
    git(tmp_path, "init", "-q", "-b", "main")
    git(tmp_path, "config", "core.hooksPath", str(hook.parent))
    git(tmp_path, "config", "user.name", "Someone Else")
    git(tmp_path, "config", "user.email", "else@example.invalid")
    ambient = dict(os.environ)
    repo = RealRepo(tmp_path, ambient=ambient, env=hardened_env(ambient, identity=Identity("bot", "bot@localhost")))
    (tmp_path / "a.txt").write_text("1", encoding="utf-8")
    wt = repo.worktree(tmp_path)
    wt.stage(["a.txt"])
    assert type(wt.record_with_hooks("first", paths="staged")).__name__ == "Recorded"  # the hook did not run
    assert git(tmp_path, "log", "-1", "--format=%an <%ae> / %cn").strip() == "bot <bot@localhost> / bot"


def test_the_push_bar_stops_every_push_and_leaves_fetch_alone(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    apply_hermetic_env(monkeypatch, identity=Identity("t", "t@example.invalid"), home=tmp_path / "home")
    origin = tmp_path / "o.git"
    git(tmp_path, "init", "-q", "--bare", "-b", "main", str(origin))
    work = tmp_path / "w"
    git(tmp_path, "clone", "-q", str(origin), "w")
    (work / "a").write_text("1", encoding="utf-8")
    git(work, "add", "a")
    git(work, "commit", "-q", "-m", "one")
    barred = RealRepo(work, ambient=dict(os.environ), env=push_barred_env())
    with pytest.raises(GitUnavailable, match="push-refused"):
        barred.worktree(work).push("main")
    assert git(origin, "branch", "--list").strip() == ""  # nothing reached the origin
    assert PUSH_REFUSED in push_barred_env()["GIT_CONFIG_KEY_0"]
    barred.fetch("origin")  # fetch is untouched
