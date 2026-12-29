from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from due_schedule import (
    cron_is_due,
    is_cron_like,
    is_due,
    is_valid_cron,
    parse_interval,
    schedule_is_due,
)
from hypothesis import given, settings
from hypothesis import strategies as st


@pytest.mark.parametrize(
    ("spec", "expected"),
    [
        pytest.param("30s", timedelta(seconds=30), id="rest-199-0"),
        pytest.param("6h", timedelta(hours=6), id="rest-199-2"),
        pytest.param("1d", timedelta(days=1), id="rest-199-3"),
        pytest.param("  45m  ", timedelta(minutes=45), id="rest-199-4"),
    ],
)
def test_parse_interval_units(spec: str, expected: timedelta) -> None:
    assert parse_interval(spec) == expected


@pytest.mark.parametrize(
    "spec",
    [
        pytest.param("", id="rest-091-0"),
        pytest.param("abc", id="rest-091-1"),
        pytest.param("0s", id="rest-091-6"),
    ],
)
def test_bad_interval_strings_return_none(spec: str) -> None:
    assert parse_interval(spec) is None


def test_cron_like_is_recognized_and_not_parsed_as_interval() -> None:
    cron = "*/5 * * * *"
    assert is_cron_like(cron) is True
    assert parse_interval(cron) is None
    assert is_valid_cron(cron) is True
    assert is_cron_like("30s") is False


def test_is_due_when_interval_elapsed() -> None:
    interval = timedelta(minutes=15)
    last = datetime(2026, 6, 28, 9, 0, tzinfo=UTC)
    assert is_due(interval, last, last + timedelta(minutes=15)) is True
    assert is_due(interval, last, last + timedelta(minutes=20)) is True


def test_is_not_due_before_interval_elapsed() -> None:
    interval = timedelta(minutes=15)
    last = datetime(2026, 6, 28, 9, 0, tzinfo=UTC)
    assert is_due(interval, last, last + timedelta(minutes=14, seconds=59)) is False


def test_cron_never_run_does_not_backfire() -> None:
    now = datetime(2026, 6, 28, 14, 0, tzinfo=UTC)
    assert cron_is_due("0 3 * * *", None, now) is False


def test_cron_step_expression() -> None:
    spec = "*/15 * * * *"
    last = datetime(2026, 6, 28, 9, 0, tzinfo=UTC)
    assert cron_is_due(spec, last, datetime(2026, 6, 28, 9, 14, tzinfo=UTC)) is False
    assert cron_is_due(spec, last, datetime(2026, 6, 28, 9, 15, tzinfo=UTC)) is True


def test_invalid_cron_is_never_due() -> None:
    now = datetime(2026, 6, 28, 9, 0, tzinfo=UTC)
    assert cron_is_due("nonsense * *", None, now) is False
    assert is_valid_cron("nonsense * *") is False


def test_schedule_is_due_routes_interval() -> None:
    last = datetime(2026, 6, 28, 9, 0, tzinfo=UTC)
    assert schedule_is_due("15m", last, last + timedelta(minutes=15)) is True
    assert schedule_is_due("15m", last, last + timedelta(minutes=10)) is False


def test_schedule_is_due_routes_cron() -> None:
    last = datetime(2026, 6, 28, 3, 0, tzinfo=UTC)
    assert schedule_is_due("0 3 * * *", last, datetime(2026, 6, 29, 3, 0, tzinfo=UTC)) is True
    assert schedule_is_due("0 3 * * *", last, datetime(2026, 6, 28, 14, 0, tzinfo=UTC)) is False


@pytest.mark.parametrize(
    "spec",
    [
        pytest.param(None, id="rest-260-0"),
        pytest.param("garbage", id="rest-260-2"),
    ],
)
def test_schedule_is_due_false_for_no_or_invalid_schedule(spec: str | None) -> None:
    now = datetime(2026, 6, 28, 9, 0, tzinfo=UTC)
    assert schedule_is_due(spec, None, now) is False


def test_a_cron_spec_with_surrounding_whitespace_is_read() -> None:
    last = datetime(2026, 6, 28, 3, 0, tzinfo=UTC)
    assert is_valid_cron("  0 3 * * *  ") is True
    assert schedule_is_due("  0 3 * * *  ", last, datetime(2026, 6, 29, 3, 0, tzinfo=UTC)) is True


def test_no_spec_is_neither_cron_nor_valid() -> None:
    assert is_cron_like(None) is False
    assert is_cron_like("") is False
    assert is_valid_cron(None) is False
    assert parse_interval(None) is None


def test_an_interval_job_never_run_is_due_through_the_router() -> None:
    assert schedule_is_due("1d", None, datetime(2026, 6, 28, 9, 0, tzinfo=UTC)) is True


@pytest.mark.parametrize(
    "spec",
    [
        pytest.param("99999999999999999d", id="rest-436-1"),
    ],
)
def test_parse_interval_returns_none_for_a_count_too_large_for_a_timedelta(spec: str) -> None:
    assert parse_interval(spec) is None


@settings(derandomize=True, max_examples=200)
@given(st.text())
def test_parse_interval_never_raises_on_any_text(spec: str) -> None:
    result = parse_interval(spec)
    assert result is None or result > timedelta(0)
