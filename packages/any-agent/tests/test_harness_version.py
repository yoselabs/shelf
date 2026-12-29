import json

import pytest
from stream_proc import Captured

from any_agent.version import HarnessVersion, harness_version
from any_agent.version_check import SOURCES, check_version, fetch_latest


@pytest.mark.parametrize(
    ("installed", "latest", "behind"),
    [
        pytest.param("0.9.0", "0.10.0", True, id="rest-169-0"),
        pytest.param("2.0.0", "1.9.0", False, id="rest-169-1"),
        pytest.param("1.0.0", "1.0.0", False, id="rest-169-2"),
        pytest.param(None, "1.0.0", False, id="rest-169-3"),
        pytest.param("1.0.0", "garbage", False, id="rest-169-5"),
    ],
)
def test_version_comparison(installed, latest, behind):
    value = harness_version("codex", installed, latest)
    assert value.installed == installed
    assert value.behind is behind
    assert value.upgrade == "codex update"


@pytest.mark.parametrize(
    ("latest", "installed"),
    [
        ("1.10.0", "1.8.0"),
        (None, None),
    ],
)
def test_pi_advice_uses_native_update_and_retains_the_readiness_pin(installed, latest):
    value = harness_version("pi", installed, latest)
    assert value.installed == installed
    assert value.latest == latest
    assert value.pinned == "1.10.0"
    assert value.behind is False
    assert value.upgrade == "pi update"


@pytest.mark.parametrize(("kind", "command"), [("codex", "codex update"), ("claude", "claude update"), ("opencode", "opencode upgrade")])
def test_unpinned_harnesses_keep_their_native_upgrade_advice(kind, command):
    value = harness_version(kind, "1.0.0", "2.0.0")
    assert value.pinned is None
    assert value.behind is True
    assert value.upgrade == command
    assert HarnessVersion(installed="1.0.0", latest="2.0.0", behind=True, upgrade=command).pinned is None


@pytest.mark.parametrize(
    "kind",
    [
        "codex",
        "pi",
    ],
)
def test_cache_survives_calls_and_expires_including_offline_results(kind, tmp_path):
    env = {"HOME": str(tmp_path), "XDG_CACHE_HOME": str(tmp_path)}
    calls = []

    def fetch(kind, env, timeout):
        calls.append((kind, timeout))
        return "2.0.0" if len(calls) == 1 else None

    first = check_version(kind, "1.0.0", env, fetch=fetch, now=lambda: 100.0)
    assert first.behind is (kind != "pi")
    assert check_version(kind, "2.0.0", env, fetch=fetch, now=lambda: 101.0).behind is False
    assert len(calls) == 1
    assert check_version(kind, "1.0.0", env, fetch=fetch, now=lambda: 3701.0).latest is None
    assert check_version(kind, "1.0.0", env, fetch=fetch, now=lambda: 3702.0).latest is None
    assert len(calls) == 2


def test_unreadable_cache_is_advisory(tmp_path):
    env = {"HOME": str(tmp_path), "XDG_CACHE_HOME": str(tmp_path)}
    (tmp_path / "any-agent").write_text("not a directory")
    assert check_version("codex", "1.0.0", env, fetch=lambda *a: None).latest is None


@pytest.mark.parametrize("stamp", ["bad", True, 9999, -9999])
def test_invalid_or_expired_cache_is_refetched(stamp, tmp_path):
    env = {"HOME": str(tmp_path), "XDG_CACHE_HOME": str(tmp_path)}
    root = tmp_path / "any-agent"
    root.mkdir()
    (root / "codex-version.json").write_text(json.dumps({"checked": stamp, "latest": "9.0.0"}))
    result = check_version("codex", "1.0.0", env, fetch=lambda *a: "2.0.0", now=lambda: 100.0)
    assert result.latest == "2.0.0"


@pytest.mark.parametrize(
    ("response", "kind"),
    [
        ("version", "claude"),
        ("version", "codex"),
        ("version", "opencode"),
        ("version", "pi"),
        ("malformed", "claude"),
        ("malformed", "codex"),
        ("timeout", "claude"),
        ("timeout", "codex"),
        ("offline", "claude"),
        ("offline", "codex"),
    ],
)
def test_public_release_sources_are_bounded_and_never_invoke_update(kind, response, monkeypatch):
    def capture(argv, **kwargs):
        assert argv == ["curl", "-q", "-fsSL", "--max-time", "1.0", SOURCES[kind]]
        assert kwargs["timeout"] <= 1.1
        assert kwargs["env"] == {"PATH": "/fake"}
        body = b"1.2.3\n" if kind == "claude" else b'{"version":"1.2.3"}'
        return Captured(
            exit=1 if response == "offline" else 0,
            out=b"bad" if response == "malformed" else body,
            err=b"",
            secs=0,
            timed_out=response == "timeout",
        )

    monkeypatch.setattr("any_agent.version_check.stream_proc.capture", capture)
    assert fetch_latest(kind, {"PATH": "/fake"}, 1.0) == ("1.2.3" if response == "version" else None)
