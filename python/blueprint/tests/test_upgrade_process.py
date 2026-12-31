from __future__ import annotations

import subprocess
from typing import TYPE_CHECKING

import pytest
import stream_proc

from blueprint import pinned_render, upgrade_steps

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path


def test_polluted_environment_never_reaches_upgrade_runner(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    pollution = dict.fromkeys(
        (
            "UV_PROJECT",
            "UV_WORKING_DIRECTORY",
            "UV_PROJECT_ENVIRONMENT",
            "UV_FROZEN",
            "UV_LOCKED",
            "UV_NO_SYNC",
            "VIRTUAL_ENV",
            "GIT_DIR",
            "GIT_WORK_TREE",
            "GIT_INDEX_FILE",
            "GIT_COMMON_DIR",
            "GIT_NAMESPACE",
            "GIT_CONFIG_COUNT",
            "GIT_CONFIG_KEY_0",
            "GIT_CONFIG_VALUE_0",
            "SECRET_TOKEN",
            "UV_PYTHON",
        ),
        "bad",
    )
    allowed = dict.fromkeys(
        (
            "PATH",
            "HOME",
            "USER",
            "XDG_CONFIG_HOME",
            "XDG_CACHE_HOME",
            "XDG_DATA_HOME",
            "XDG_STATE_HOME",
            "XDG_RUNTIME_DIR",
            "UV_OFFLINE",
            "UV_PYTHON_DOWNLOADS",
            "UV_INSECURE_HOST",
            "NETRC",
            "GIT_SSH_COMMAND",
            "GIT_SSH",
            "GIT_ASKPASS",
            "GIT_TERMINAL_PROMPT",
            "LANG",
            "LC_ALL",
            "LC_TIME",
            "TMPDIR",
            "SSL_CERT_FILE",
            "SSL_CERT_DIR",
            "SSH_AUTH_SOCK",
            "https_proxy",
            "HTTP_PROXY",
            "NO_PROXY",
            "all_proxy",
            "UV_CACHE_DIR",
            "UV_INDEX_PRIVATE",
            "UV_DEFAULT_INDEX",
            "UV_INDEX_URL",
            "UV_EXTRA_INDEX_URL",
            "UV_KEYRING_PROVIDER",
            "UV_HTTP_TIMEOUT",
            "UV_NATIVE_TLS",
            "UV_PYTHON_INSTALL_DIR",
        ),
        "allowed",
    )
    calls: list[dict[str, str]] = []

    def record(argv: tuple[str, ...], *, cwd: Path, env: Mapping[str, str]) -> None:
        calls.append(dict(env))

    monkeypatch.setattr(upgrade_steps.render, "write", lambda repo: [])
    upgrade_steps.Steps(tmp_path, (".",)).execute(record, pollution | allowed)
    assert calls == [allowed, allowed]


@pytest.mark.parametrize("failure", ["exit", "timeout"])
@pytest.mark.parametrize(
    "stderr",
    ["\n".join(f"uv diagnostic {index}" for index in range(100)), "x" * 12000 + "\nuv diagnostic 99"],
    ids=["lines", "bytes"],
)
def test_process_errors_keep_bounded_stderr(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, failure: str, stderr: str) -> None:
    def fake_run(argv: tuple[str, ...], **kwargs: object) -> subprocess.CompletedProcess[str]:
        assert argv == ("uv", "lock")
        assert kwargs == {
            "cwd": tmp_path,
            "env": {"PATH": "/tools"},
            "check": False,
            "capture_output": True,
            "text": True,
            "timeout": 300,
        }
        if failure == "timeout":
            raise subprocess.TimeoutExpired(argv, 300, stderr=stderr.encode())
        return subprocess.CompletedProcess(argv, 9, "", stderr)

    monkeypatch.setattr(upgrade_steps.subprocess, "run", fake_run)
    monkeypatch.setattr(stream_proc, "completed", fake_run)
    monkeypatch.setattr(upgrade_steps.subprocess, "Popen", fake_run)
    with pytest.raises(Exception, match="uv diagnostic 99") as caught:
        upgrade_steps.run_process(("uv", "lock"), cwd=tmp_path, env={"PATH": "/tools", "UV_FROZEN": "1"})
    assert "uv diagnostic 0\n" not in str(caught.value)
    assert len(str(caught.value)) < 5000


@pytest.mark.parametrize(("tool", "action"), [("uv", "lock"), ("uv", "sync"), ("pnpm", "install"), ("npm", "install"), ("mise", "lock")])
def test_dependency_commands_announce_start_and_kill_at_a_short_deadline(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tool: str, action: str
) -> None:
    def hanging(argv: tuple[str, ...], **kwargs: object) -> subprocess.CompletedProcess[str]:
        limit = kwargs["timeout"]
        assert isinstance(limit, (float, int))
        assert 0 < limit <= 300
        assert f"starting: {tool} {action}" in capsys.readouterr().err
        raise subprocess.TimeoutExpired(argv, limit)

    monkeypatch.setattr(subprocess, "run", hanging)
    monkeypatch.setattr(stream_proc, "completed", hanging)
    with pytest.raises(Exception, match="timed out"):
        upgrade_steps.run_process((tool, action), cwd=tmp_path, env={})
    assert f"killed: {tool} {action}" in capsys.readouterr().err


@pytest.mark.parametrize("stderr", ["adopt: pin tools ...\n", b"adopt: pin tools ...\n"])
def test_the_pinned_engine_probe_cannot_hide_an_unbounded_implicit_sync(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], stderr: str | bytes
) -> None:
    argv = ("uv", "run", "--frozen", "blueprint", "gate", "render", "--check")

    def hanging(command: tuple[str, ...], **kwargs: object) -> subprocess.CompletedProcess[str]:
        assert command == argv
        assert kwargs["timeout"] == 300
        assert "starting: uv run" in capsys.readouterr().err
        raise subprocess.TimeoutExpired(command, 300, stderr=stderr)

    monkeypatch.setattr(subprocess, "run", hanging)
    monkeypatch.setattr(stream_proc, "completed", hanging)
    with pytest.raises(subprocess.TimeoutExpired):
        pinned_render.run_check(argv, cwd=tmp_path, env={})
    output = capsys.readouterr().err
    assert "killed: uv run" in output
    assert "adopt: pin tools ..." in output
