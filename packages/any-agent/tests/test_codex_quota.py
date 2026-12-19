"""Native quota refresh uses a fake stdio server, never a login or inference turn."""

import json
import subprocess
import sys
from unittest.mock import patch

import pytest

from any_agent import CodexHarness
from any_agent.harnesses import codex_quota
from any_agent.quota import QuotaReading, QuotaWindow


def server(tmp_path, response):
    path = tmp_path / "codex"
    path.write_text(
        f"#!{sys.executable}\n"
        "import json, os, signal, sys\n"
        "assert 'SYNTHETIC_SECRET' not in os.environ\n"
        "assert json.loads(input())['method'] == 'initialize'\n"
        "print(json.dumps({'id': 1, 'result': {}}), flush=True)\n"
        "assert json.loads(input())['method'] == 'initialized'\n"
        "assert json.loads(input())['method'] == 'account/rateLimits/read'\n" + response
    )
    path.chmod(0o700)
    return {"PATH": str(tmp_path), "HOME": str(tmp_path), "SYNTHETIC_SECRET": "test-only"}


def test_fresh_read_preserves_windows_buckets_and_observation_time(tmp_path, monkeypatch):
    window = {"usedPercent": 76, "windowDurationMins": 10080, "resetsAt": 12345}
    response = {"rateLimitsByLimitId": {"codex": {"primary": window}, "codex_other": {"secondary": window}}}
    env = server(tmp_path, f"print({json.dumps(json.dumps({'id': 2, 'result': response}))}, flush=True)\n")
    monkeypatch.setattr(codex_quota.time, "time", lambda: 2000)
    with patch.object(codex_quota, "popen_registered", wraps=codex_quota.popen_registered) as spawn:
        readings = codex_quota.read_fresh(env)
    assert [(r.source, r.at, r.windows[0].name) for r in readings] == [("codex", 2000, "primary"), ("codex:codex_other", 2000, "secondary")]
    assert readings[0].windows[0].used_percent == 76
    assert readings[0].windows[0].window_minutes == 10080
    assert readings[0].windows[0].resets_at == 12345
    assert spawn.call_args.kwargs["stderr"] == subprocess.DEVNULL


@pytest.mark.parametrize(
    "response", ["print('malformed', flush=True)\n", 'print(\'{"id":2,"result":[]}\', flush=True)\n', "signal.pause()\n"]
)
def test_bad_or_timed_out_server_returns_no_reading_and_is_reaped(tmp_path, monkeypatch, response):
    env = server(tmp_path, response)
    monkeypatch.setattr(codex_quota, "TIMEOUT", 1.0)
    children = []
    original = codex_quota.popen_registered

    def spawn(*args, **kwargs):
        child, identity = original(*args, **kwargs)
        children.append(child)
        return child, identity

    monkeypatch.setattr(codex_quota, "popen_registered", spawn)
    assert codex_quota.read_fresh(env) == ()
    assert len(children) == 1 and children[0].returncode is not None


@pytest.mark.parametrize("age,refresh,expected_calls", [(299, True, 0), (300, True, 1), (301, False, 0)])
def test_harness_refresh_is_opt_in_and_only_for_stale_evidence(tmp_path, monkeypatch, age, refresh, expected_calls):
    old = (QuotaReading(at=2000 - age, windows=(QuotaWindow(name="primary", used_percent=10, window_minutes=300),)),)
    monkeypatch.setattr(codex_quota, "read", lambda *_: old)
    monkeypatch.setattr(codex_quota.time, "time", lambda: 2000)
    with patch.object(codex_quota, "read_fresh", return_value=()) as fresh:
        assert CodexHarness(env={}).quota({}, 3, refresh=refresh) == old
    assert fresh.call_count == expected_calls


def test_missing_executable_is_unavailable(tmp_path):
    assert codex_quota.read_fresh({"PATH": str(tmp_path), "HOME": str(tmp_path)}) == ()


@pytest.mark.parametrize("used", [True, -1, "76", float("inf")])
def test_legacy_bucket_shape_rejects_invalid_windows_without_losing_secondary(tmp_path, used):
    result = {
        "rateLimits": {
            "primary": {"usedPercent": used, "windowDurationMins": 300},
            "secondary": {"usedPercent": 0, "windowDurationMins": 10080},
        }
    }
    env = server(tmp_path, f"print({json.dumps(json.dumps({'id': 2, 'result': result}))}, flush=True)\n")
    (reading,) = codex_quota.read_fresh(env)
    assert [w.name for w in reading.windows] == ["secondary"]


@pytest.mark.parametrize("saved", [(), (QuotaReading(at=1, windows=()),)])
def test_requested_refresh_supplies_live_evidence_when_rollouts_are_absent_or_stale(monkeypatch, saved):
    live = (QuotaReading(at=2000, windows=(QuotaWindow(name="primary", used_percent=5, window_minutes=300),)),)
    monkeypatch.setattr(codex_quota, "read", lambda *_: saved)
    monkeypatch.setattr(codex_quota.time, "time", lambda: 2000)
    monkeypatch.setattr(codex_quota, "read_fresh", lambda _: live)
    assert CodexHarness(env={}).quota({}, 3, refresh=True) == live
