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
    assert len(children) == 1
    assert children[0].returncode is not None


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


def window(name: str, used: float, resets_at: float) -> QuotaWindow:
    return QuotaWindow(name=name, used_percent=used, window_minutes=300 if name == "primary" else 10080, resets_at=resets_at)


REACHED = (
    "rate_limit_reached",
    "workspace_owner_credits_depleted",
    "workspace_member_credits_depleted",
    "workspace_owner_usage_limit_reached",
    "workspace_member_usage_limit_reached",
)


@pytest.mark.parametrize("reached", [r for r in REACHED if not r.endswith("credits_depleted")])
@pytest.mark.parametrize(
    ("windows", "name", "resets_at"),
    [
        ((window("primary", 100.0, 50.0), window("secondary", 40.0, 90.0)), "primary", 50.0),
        ((window("primary", 12.0, 50.0), window("secondary", 104.5, 90.0)), "secondary", 90.0),
        ((window("primary", 100.0, 50.0), window("secondary", 100.0, 90.0)), "secondary", 90.0),
    ],
)
def test_a_reached_limit_names_the_spent_window_and_its_reset(
    reached: str, windows: tuple[QuotaWindow, ...], name: str, resets_at: float
) -> None:
    limit = QuotaReading(at=1.0, windows=windows, reached=reached).rate_limit()
    assert (limit.window, limit.exhausted, limit.resets_at) == (name, True, resets_at)


def test_a_reached_rate_limit_without_a_full_window_names_none() -> None:
    windows = (window("primary", 97.0, 50.0), window("secondary", 99.5, 90.0))
    limit = QuotaReading(at=1.0, windows=windows, reached="rate_limit_reached").rate_limit()
    assert (limit.window, limit.exhausted, limit.resets_at) == (None, True, None)


@pytest.mark.parametrize("reached", REACHED[1:])
def test_spent_credits_or_a_spend_cap_do_not_borrow_an_unspent_windows_reset(reached: str) -> None:
    windows = (window("primary", 40.0, 50.0), window("secondary", 60.0, 90.0))
    limit = QuotaReading(at=1.0, windows=windows, reached=reached).rate_limit()
    assert (limit.window, limit.exhausted, limit.resets_at) == (None, True, None)


def test_no_reached_type_is_not_exhaustion_even_at_a_full_window() -> None:
    limit = QuotaReading(at=1.0, windows=(window("primary", 100.0, 50.0),)).rate_limit()
    assert (limit.window, limit.exhausted, limit.resets_at) == (None, False, None)
