from __future__ import annotations

import os
import shutil
import subprocess
from contextlib import nullcontext
from typing import TYPE_CHECKING

import pytest

if TYPE_CHECKING:
    from pathlib import Path

from tools.consumer_replay import consumer_replay, starter_trial


def test_starter_environment_keeps_tools_and_home_without_caller_secrets(tmp_path: Path) -> None:
    outer = {
        "PATH": os.environ["PATH"],
        "HOME": str(tmp_path),
        "LANG": "C.UTF-8",
        "LC_TIME": "C",
        "UV_CACHE_DIR": str(tmp_path / "cache"),
        "FAKE_SECRET_TOKEN": "secret",
        "MISE_TRUSTED_CONFIG_PATHS": "/untrusted",
        "GIT_CONFIG_GLOBAL": "/untrusted",
    }
    overlay = {"XDG_CONFIG_HOME": str(tmp_path / "xdg"), "UV_NO_GITHUB_FAST_PATH": "1"}
    env = starter_trial.build_env(outer, overlay)
    assert shutil.which("git", path=env["PATH"])
    assert env["HOME"] == str(tmp_path)
    assert env["LANG"] == "C.UTF-8"
    assert env["LC_TIME"] == "C"
    assert env["UV_CACHE_DIR"] == outer["UV_CACHE_DIR"]
    assert overlay.items() <= env.items()
    assert not {"FAKE_SECRET_TOKEN", "MISE_TRUSTED_CONFIG_PATHS", "GIT_CONFIG_GLOBAL"} & env.keys()


@pytest.mark.parametrize(
    ("name", "value", "allowed"),
    [
        ("HTTPS_PROXY", "http://proxy.example:8080", True),
        ("https_proxy", "http://user:password@proxy.example:8080", False),
        ("ALL_PROXY", "socks5://proxy.example:1080", True),
        ("HTTP_PROXY", "http://proxy.example?token=secret", False),
        ("HTTP_PROXY", "http://proxy.example/secret", False),
        ("HTTP_PROXY", "http://[invalid", False),
        ("no_proxy", "localhost,.example", True),
        ("NO_PROXY", "user:password@proxy.example", False),
    ],
)
def test_starter_environment_passes_only_credential_free_proxies(name: str, value: str, *, allowed: bool) -> None:
    assert (name in starter_trial.build_env({name: value}, {})) is allowed


def test_replay_starter_uses_the_filtered_environment(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    found = consumer_replay.Candidate(tmp_path / "shelf", "sha", "0", "tag")
    monkeypatch.setenv("FAKE_SECRET_TOKEN", "secret")
    monkeypatch.setenv("HOME", str(tmp_path))

    def ignore_signal(*_args: object) -> None:
        return

    def scratch() -> nullcontext[str]:
        return nullcontext(str(tmp_path))

    def candidate(*_args: object) -> nullcontext[consumer_replay.Candidate]:
        return nullcontext(found)

    def engine(_found: consumer_replay.Candidate) -> tuple[str, ...]:
        return ("blueprint",)

    def commands() -> consumer_replay.Commands:
        return consumer_replay.Commands(engine, ())

    monkeypatch.setattr(consumer_replay.signal, "signal", ignore_signal)
    monkeypatch.setattr(consumer_replay.replay_scratch, "scratch", scratch)
    monkeypatch.setattr(consumer_replay, "candidate", candidate)
    monkeypatch.setattr(consumer_replay, "real_commands", commands)

    def start(_repo: Path, _engine: object, env: dict[str, str]) -> None:
        assert shutil.which("git", path=env["PATH"])
        assert env["HOME"] == str(tmp_path)
        assert "FAKE_SECRET_TOKEN" not in env
        assert env["XDG_CONFIG_HOME"] == str(tmp_path / "xdg")
        assert env["MISE_TRUSTED_CONFIG_PATHS"] == str(found.path)
        message = "starter reached"
        raise RuntimeError(message)

    monkeypatch.setattr(starter_trial, "run", start)
    with pytest.raises(RuntimeError, match="starter reached"):
        consumer_replay.main(["--starter"])


def test_release_starter_trial_installs_only_through_the_process_boundary(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[list[str]] = []

    def launch(argv: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
        calls.append(argv)
        return subprocess.CompletedProcess(argv, 0, '{"digest":"approved"}', "")

    monkeypatch.setattr(subprocess, "run", launch)
    starter_trial.run(tmp_path / "new", ("blueprint",), {})
    assert calls[0] == ["git", "init"]
    assert calls[1][:3] == ["uv", "init", "--package"]
    assert calls[2] == ["blueprint", "--json"]
    assert calls[3] == ["blueprint", "apply", "--approve", "approved"]
    assert calls[4] == ["uv", "run", "just", "check"]


def test_release_node_starter_trial_uses_one_apply_then_the_gate(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[list[str]] = []
    environments: list[object] = []

    def launch(argv: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        calls.append(argv)
        environments.append(kwargs["env"])
        return subprocess.CompletedProcess(argv, 0, '{"digest":"approved"}', "")

    monkeypatch.setattr(subprocess, "run", launch)
    repo = tmp_path / "new-node"
    starter_trial.node(repo, ("blueprint",), {})
    assert calls == [
        ["git", "init"],
        ["npm", "init", "-y"],
        ["blueprint", "--json"],
        ["blueprint", "apply", "--approve", "approved"],
        ["just", "check"],
    ]
    assert all(environment == {"MISE_TRUSTED_CONFIG_PATHS": str(repo)} for environment in environments)
