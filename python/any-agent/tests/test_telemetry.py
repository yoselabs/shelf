import json
from dataclasses import replace
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st

from any_agent import Summary, Usage, quota_windows, rollout_turns, sum_usage
from any_agent.quota import QuotaReading, QuotaWindow

GOLDEN = Path(__file__).parent / "golden" / "rollout_telemetry.jsonl"


def test_rollout_reports_requests_once_with_models_unknown_counts_and_measured_intervals(tmp_path):
    path = tmp_path / "rollout.jsonl"
    path.write_bytes(GOLDEN.read_bytes() + b'{"timestamp":"2026-12-11T12:00:31Z"')
    turns = rollout_turns(path)
    assert [t.usage for t in turns] == [
        Usage(input=100, cached=50, output=1, requests=1, incomplete=False),
        Usage(input=100, cached=50, output=100, requests=1, incomplete=False),
        Usage(input=100, output=0, requests=1, incomplete=True),
    ]
    assert [t.model for t in turns] == ["model-a", "model-a", "model-b"]
    assert [t.duration for t in turns] == [None, 10, 10]
    assert [t.incomplete for t in turns] == [False, False, True]


def test_quota_file_and_decoded_events_report_the_same_validated_windows():
    readings = quota_windows(GOLDEN)
    assert len(readings) == 2
    assert readings[0].windows[0].window_minutes == 10080
    assert readings[0].windows[0].used_percent == 40
    assert readings[1].windows[0].window_minutes == 300
    assert readings[1].windows[0].resets_at == 1797557833
    assert readings[1].reached == "primary"
    events = [json.loads(line) for line in GOLDEN.read_text().splitlines() if line.startswith("{")]
    assert quota_windows(events) == readings


@pytest.mark.parametrize("bad", [None, True, -1, "40", float("nan"), float("inf"), 10**400])
def test_quota_refuses_invalid_percent_without_losing_the_other_window(bad):
    event = {
        "timestamp": "2026-12-11T12:00:00Z",
        "type": "event_msg",
        "payload": {
            "rate_limits": {
                "primary": {"used_percent": bad, "window_minutes": 300},
                "secondary": {"used_percent": 0, "window_minutes": 10080},
            }
        },
    }
    (reading,) = quota_windows([event])
    assert [window.name for window in reading.windows] == ["secondary"]


@pytest.mark.parametrize("bad", [None, True, 0, -1, 1.5, "300", float("nan"), float("inf"), 10**400])
def test_quota_refuses_invalid_window_minutes(bad):
    event = {
        "timestamp": "2026-12-11T12:00:00Z",
        "payload": {
            "rate_limits": {
                "primary": {"used_percent": 40, "window_minutes": bad},
            }
        },
    }
    assert quota_windows([event]) == ()


def test_quota_tail_keeps_event_order_and_ignores_torn_final_line(tmp_path):
    path = tmp_path / "rollout.jsonl"
    event = {
        "timestamp": "2026-12-11T12:00:00Z",
        "payload": {
            "rate_limits": {
                "primary": {"used_percent": 40, "window_minutes": 300},
            }
        },
    }
    line = json.dumps(event).encode()
    path.write_bytes(b"x" * 262144 + b"\n" + line + b"\n" + line)
    assert len(quota_windows(path)) == 1


def test_missing_files_raise_for_the_callers_handler(tmp_path):
    with pytest.raises(FileNotFoundError):
        rollout_turns(tmp_path / "missing")
    with pytest.raises(FileNotFoundError):
        quota_windows(tmp_path / "missing")


def test_usage_totals_propagate_each_unknown_and_the_incomplete_marker():
    complete = Usage(input=100, cached=50, output=10, requests=1, incomplete=False)
    assert sum_usage([complete, complete]) == Usage(input=200, cached=100, output=20, requests=2, incomplete=False)
    assert sum_usage([complete, replace(complete, cached=None, incomplete=True)]) == Usage(
        input=200,
        output=20,
        requests=2,
        incomplete=True,
    )
    assert sum_usage([complete, None]) == Usage(incomplete=True)
    assert sum_usage([]) == Usage()
    assert sum_usage([complete, replace(complete, incomplete=None)]).incomplete is None


def test_an_incomplete_marker_without_counts_is_still_usage():
    assert Summary(res={"usage_incomplete": True}).usage() == Usage(incomplete=True)


@pytest.mark.parametrize(
    "bad",
    [
        pytest.param(None, id="rest-121-0"),
        pytest.param(True, id="rest-121-1"),
        pytest.param(-1, id="rest-121-2"),
        pytest.param(1.5, id="rest-121-3"),
    ],
)
def test_rollout_invalid_counts_stay_unknown(tmp_path, bad):
    path = tmp_path / "rollout.jsonl"
    event = {
        "timestamp": "2026-12-11T12:00:00Z",
        "type": "token_count",
        "info": {
            "last_token_usage": {
                "input_tokens": bad,
                "cached_input_tokens": 0,
                "output_tokens": 0,
                "reasoning_output_tokens": bad,
            }
        },
    }
    path.write_text(json.dumps(event) + "\n")
    (turn,) = rollout_turns(path)
    assert turn.usage.input is None
    assert turn.usage.reasoning is None
    assert turn.usage.cached == 0
    assert turn.usage.output == 0
    assert turn.incomplete


@pytest.mark.parametrize(
    "bad",
    [
        pytest.param(None, id="rest-222-0"),
        pytest.param("broken", id="rest-222-2"),
        pytest.param("2026-12-11T12:00:00", id="rest-222-3"),
    ],
)
def test_invalid_vendor_timestamps_are_not_evidence(tmp_path, bad):
    event = {
        "timestamp": bad,
        "type": "token_count",
        "info": {"last_token_usage": {"output_tokens": 0}},
        "rate_limits": {"primary": {"used_percent": 0, "window_minutes": 300}},
    }
    path = tmp_path / "rollout.jsonl"
    path.write_text(json.dumps(event) + "\n")
    assert rollout_turns(path) == ()
    assert quota_windows(path) == ()


def test_rollout_without_running_totals_keeps_distinct_reports_and_refuses_nonpositive_intervals(tmp_path):
    path = tmp_path / "rollout.jsonl"
    event = {"type": "token_count", "info": {"last_token_usage": {"input_tokens": 100, "cached_input_tokens": 50, "output_tokens": 0}}}
    times = ["12:00:10", "12:00:10", "12:00:05", "12:00:20"]
    path.write_text("".join(json.dumps(event | {"timestamp": f"2026-12-11T{at}Z"}) + "\n" for at in times))
    turns = rollout_turns(path)
    assert [t.duration for t in turns] == [None, None, None, 15]
    assert all(t.model == "" and not t.incomplete for t in turns)


def test_quota_preserves_reports_over_one_hundred_percent_and_unknown_reset():
    event = {
        "timestamp": "2026-12-11T12:00:00Z",
        "rate_limits": {
            "primary": {"used_percent": 110, "window_minutes": 300, "resets_at": float("nan")},
        },
    }
    (reading,) = quota_windows([event, [], None, "unrelated"])
    assert reading.windows[0].used_percent == 110
    assert reading.windows[0].resets_at is None


def test_usage_aggregation_does_not_add_cumulative_thread_history():
    used = Usage(input=5, cumulative=Usage(input=100), incomplete=False)
    assert sum_usage([used, used]) == Usage(input=10, incomplete=False)


FIVE_HOUR = QuotaWindow(name="primary", used_percent=100, window_minutes=300, resets_at=1800000000.0)
WEEKLY = QuotaWindow(name="secondary", used_percent=104, window_minutes=10080, resets_at=1800500000.0)
PARTLY = QuotaWindow(name="secondary", used_percent=40, window_minutes=10080, resets_at=1800500000.0)


@pytest.mark.parametrize(
    ("windows", "reached", "expected"),
    [
        ((FIVE_HOUR, PARTLY), "rate_limit_reached", ("primary", True, 1800000000.0, "rate_limit_reached")),
        ((FIVE_HOUR, WEEKLY), "rate_limit_reached", ("secondary", True, 1800500000.0, "rate_limit_reached")),
        ((PARTLY,), "rate_limit_reached", (None, True, None, "rate_limit_reached")),
        ((FIVE_HOUR,), "workspace_member_usage_limit_reached", ("primary", True, 1800000000.0, "workspace_member_usage_limit_reached")),
        ((FIVE_HOUR,), "workspace_owner_credits_depleted", (None, True, None, "workspace_owner_credits_depleted")),
        ((PARTLY,), "workspace_member_credits_depleted", (None, True, None, "workspace_member_credits_depleted")),
        ((FIVE_HOUR,), "synthetic-private-value", ("primary", True, 1800000000.0, None)),
        ((FIVE_HOUR, WEEKLY), None, (None, False, None, None)),
    ],
)
def test_a_codex_reading_names_the_full_window_only_when_the_vendor_says_a_limit_was_reached(
    windows: tuple[QuotaWindow, ...], reached: str | None, expected: tuple[str | None, bool, float | None, str | None]
) -> None:
    limit = QuotaReading(at=1.0, windows=windows, reached=reached).rate_limit()
    assert (limit.window, limit.exhausted, limit.resets_at, limit.status) == expected


@given(st.lists(st.dictionaries(st.text(max_size=5), st.none() | st.integers() | st.text(max_size=5), max_size=3), max_size=8))
def test_quota_windows_reads_at_most_one_reading_per_event(events: list[dict[str, int | str | None]]) -> None:
    readings = quota_windows(list(events))
    assert len(readings) <= len(events)
    assert all(reading.windows for reading in readings)
