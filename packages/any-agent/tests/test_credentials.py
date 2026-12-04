"""locate: the executable on the injected PATH, the file login codex needs, and an allow-listed environment."""

from pathlib import Path

import pytest

from any_agent.credentials import CredentialReason, CredentialsUnavailableError, locate


def exe(tmp_path: Path, name: str) -> Path:
    path = tmp_path / "bin" / name
    path.parent.mkdir(exist_ok=True)
    path.write_text("#!/bin/sh\n")
    path.chmod(0o755)
    return path


def reason(kind: str, environ: dict[str, str], **kw: object) -> CredentialReason:
    with pytest.raises(CredentialsUnavailableError) as info:
        locate(kind, environ, **kw)  # type: ignore[arg-type]
    return info.value.reason


def test_each_miss_has_its_reason(tmp_path: Path) -> None:
    on_path = str(tmp_path / "bin")
    exe(tmp_path, "codex")
    assert reason("codex", {}) is CredentialReason.PATH
    assert reason("claude", {"PATH": on_path}) is CredentialReason.EXECUTABLE
    assert reason("codex", {"PATH": on_path}) is CredentialReason.HOME
    assert reason("codex", {"PATH": on_path, "HOME": str(tmp_path)}) is CredentialReason.AUTH


def test_codex_needs_its_file_login_and_claude_does_not(tmp_path: Path) -> None:
    on_path = str(tmp_path / "bin")
    found = exe(tmp_path, "codex")
    (tmp_path / ".codex").mkdir()
    (tmp_path / ".codex" / "auth.json").write_text("{}")
    assert locate("codex", {"PATH": on_path, "HOME": str(tmp_path)}).exe == str(found)
    exe(tmp_path, "claude")
    assert locate("claude", {"PATH": on_path}).exe == str(tmp_path / "bin" / "claude")


def test_the_environment_is_an_allow_list_without_the_venv(tmp_path: Path) -> None:
    venv_bin = str(tmp_path / "venv" / "bin")
    on_path = str(tmp_path / "bin")
    exe(tmp_path, "claude")
    environ = {
        "PATH": f"{venv_bin}:{on_path}",
        "VIRTUAL_ENV": str(tmp_path / "venv"),
        "HOME": "/h",
        "LC_ALL": "C",
        "HTTPS_PROXY": "p",
        "DATABASE_URL": "x",
        "GIT_CONFIG_COUNT": "1",
        "MY_PASS": "1",
        "API_TOKEN": "t",
    }
    env = locate("claude", environ, allow=("MY_PASS",)).env
    assert env == {"PATH": on_path, "HOME": "/h", "LC_ALL": "C", "HTTPS_PROXY": "p", "MY_PASS": "1"}
