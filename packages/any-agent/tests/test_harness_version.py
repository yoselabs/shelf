"""Advisory versions are numeric evidence and never an admission decision."""

import json

import pytest
from stream_proc import Captured

from any_agent.version import harness_version
from any_agent.version_check import SOURCES, check_version, fetch_latest


@pytest.mark.parametrize(
    ("installed", "latest", "behind"),
    [
        ("0.9.0", "0.10.0", True),
        ("2.0.0", "1.9.0", False),
        ("1.0.0", "1.0.0", False),
        (None, "1.0.0", False),
        ("1.0.0", None, False),
        ("1.0.0", "garbage", False),
    ],
)
def test_version_comparison(installed, latest, behind):
    value = harness_version("codex", installed, latest)
    assert value.installed == installed
    assert value.behind is behind
    assert value.upgrade == "codex update"


@pytest.mark.parametrize("kind", ["claude", "codex", "opencode", "pi"])
def test_cache_survives_calls_and_expires_including_offline_results(kind, tmp_path):
    env = {"HOME": str(tmp_path), "XDG_CACHE_HOME": str(tmp_path)}
    calls = []

    def fetch(kind, env, timeout):
        calls.append((kind, timeout))
        return "2.0.0" if len(calls) == 1 else None

    first = check_version(kind, "1.0.0", env, fetch=fetch, now=lambda: 100.0)
    assert first.behind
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


@pytest.mark.parametrize("kind", ["claude", "codex", "opencode", "pi"])
@pytest.mark.parametrize("response", ["version", "malformed", "timeout", "offline"])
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
