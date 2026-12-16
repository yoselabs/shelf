"""Readiness is typed evidence, never a provider-name string convention."""

import pytest

from any_agent import ClaudeHarness, HarnessPin, OpenCodeHarness, PiHarness, Profile
from any_agent.readiness import readiness


def executable(tmp_path, name, body):
    path = tmp_path / name
    path.write_text("#!/bin/sh\n" + body + "\n")
    path.chmod(0o755)
    return str(path)


@pytest.mark.parametrize(("login", "state"), [(True, "ok"), (False, "not_ready"), (None, "unverified")])
def test_login_states_are_independent_of_reason(login, state, tmp_path, monkeypatch):
    exe = executable(tmp_path, "claude", "echo '2.1.0'")
    env = {"HOME": str(tmp_path), "PATH": str(tmp_path)}
    harness = ClaudeHarness(env=env)
    monkeypatch.setattr(harness, "login_probe", lambda timeout, **kw: (login, "same words"))
    result = readiness(harness, env)
    assert result.login.state == state
    assert result.login.reason == "same words"
    assert result.executable == exe
    assert result.version == "2.1.0"
    assert result.state == {True: "ready", False: "not_ready", None: "unverified"}[login]


@pytest.mark.parametrize("version", ["1.8.0", "1.10.0", "1.11.0", "unknown"])
def test_pi_requires_documented_version_and_retains_unverified_login(version, tmp_path):
    executable(tmp_path, "pi", "echo '" + version + "'")
    env = {"HOME": str(tmp_path), "PATH": str(tmp_path)}
    result = readiness(PiHarness(env=env), env, fetch=lambda *a: "1.10.0")
    assert result.state == ("unverified" if version == "1.10.0" else "not_ready")
    assert result.stage == ("login" if version == "1.10.0" else "version")
    assert result.harness_version is not None
    assert result.harness_version.pinned == "1.10.0"
    assert result.harness_version.behind is False
    assert result.harness_version.upgrade == "pi update"
    if version != "1.10.0":
        assert "version drifted: pinned 1.10.0" in result.reason


def test_missing_executable_is_not_ready(tmp_path):
    env = {"HOME": str(tmp_path), "PATH": str(tmp_path)}
    result = readiness(ClaudeHarness(env=env), env)
    assert result.state == "not_ready"
    assert result.stage == "executable"
    assert result.executable is None


@pytest.mark.parametrize("problem", ["sandbox", "preflight", "vendor", "none"])
def test_opencode_readiness_owns_provider_preflight(problem, tmp_path, monkeypatch):
    executable(tmp_path, "opencode", "echo '1.2.3'")
    env = {"HOME": str(tmp_path), "PATH": str(tmp_path)}
    harness = OpenCodeHarness(Profile(providers=("opencode",), own_data=True, price="free"), env=env)
    monkeypatch.setattr(harness, "supported", lambda: problem != "sandbox")
    monkeypatch.setattr("any_agent.readiness.preflight", lambda: "broken" if problem == "preflight" else None)
    monkeypatch.setattr(harness, "free_model_ok", lambda model, env: problem != "vendor")
    result = readiness(harness, env, model="opencode/deepseek-v4.1-flash-free")
    assert result.state == ("ready" if problem == "none" else "not_ready")
    assert result.stage == (None if problem == "none" else problem)


def test_pin_kind_must_match_harness(tmp_path):
    with pytest.raises(ValueError, match="kind"):
        readiness(ClaudeHarness(env={}), {}, pin=HarnessPin(kind="codex", version="1.2.3"))


@pytest.mark.parametrize("latest", ["3.0.0", None])
def test_release_advice_never_blocks_login_or_pin_evidence(latest, tmp_path, monkeypatch):
    executable(tmp_path, "claude", "echo '2.1.0'")
    env = {"HOME": str(tmp_path), "PATH": str(tmp_path)}
    harness = ClaudeHarness(env=env)
    monkeypatch.setattr(harness, "login_probe", lambda timeout, **kw: (True, "logged in"))
    result = readiness(harness, env, fetch=lambda *a: latest)
    assert result.state == "ready"
    assert result.harness_version is not None
    assert result.harness_version.installed == "2.1.0"
    assert result.harness_version.latest == latest
    assert result.harness_version.behind is (latest is not None)
    drift = readiness(harness, env, pin=HarnessPin(kind="claude", version="2.0.0"), fetch=lambda *a: latest)
    assert drift.state == "not_ready"
    assert drift.harness_version == result.harness_version


@pytest.mark.parametrize("auth", ["subscription", "api_key"])
@pytest.mark.parametrize("key", [None, "", "sk-test-FAKE123"])
@pytest.mark.parametrize("logged_in", ["true", "false"])
def test_readiness_uses_launch_credentials_from_given_env(auth, key, logged_in, tmp_path, caplog):
    executable(
        tmp_path,
        "claude",
        'if [ "$1" = "--version" ]; then echo 2.1.0; else echo \'{"loggedIn":' + logged_in + "}'; fi",
    )
    env = {"HOME": str(tmp_path), "PATH": str(tmp_path)}
    if key is not None:
        env["WORKER_KEY"] = key
    harness = ClaudeHarness(env={"PATH": "/nonexistent"})
    result = readiness(harness, env, auth=auth, api_key_env="WORKER_KEY", fetch=lambda *a: None)
    ready = bool(key) if auth == "api_key" else logged_in == "true"
    assert result.state == ("ready" if ready else "not_ready")
    assert result.login.state == ("ok" if ready else "not_ready")
    assert "sk-test-FAKE123" not in repr(result) + caplog.text


@pytest.mark.parametrize(("auth", "competing"), [("subscription", "ANTHROPIC_AUTH_TOKEN"), ("api_key", "CLAUDE_CODE_OAUTH_TOKEN")])
def test_readiness_refuses_the_same_competing_source_as_launch(auth, competing, tmp_path, caplog):
    executable(tmp_path, "claude", "echo 2.1.0")
    env = {"PATH": str(tmp_path), "ANTHROPIC_API_KEY": "sk-test-FAKE123", competing: "sk-test-FAKE123"}
    result = readiness(ClaudeHarness(env={}), env, auth=auth, fetch=lambda *a: None)
    assert result.state == "not_ready"
    assert competing in result.reason
    assert "sk-test-FAKE123" not in repr(result) + caplog.text
