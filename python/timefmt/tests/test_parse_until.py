from __future__ import annotations

import math
from datetime import UTC, datetime

import pytest

from timefmt import parse_until, to_epoch

NOW = 1_700_000_000.0


@pytest.mark.parametrize(
    ("text", "offset"),
    [
        pytest.param("+90m", 5400, id="rest-185-0"),
        pytest.param("+3d", 259200, id="rest-185-2"),
        pytest.param("+0m", 0, id="rest-185-3"),
        pytest.param("  +2h ", 7200, id="rest-185-4"),
    ],
)
def test_relative_units(text: str, offset: int) -> None:
    assert parse_until(text, NOW) == NOW + offset


@pytest.mark.parametrize(
    "text",
    [
        pytest.param("+5x", id="rest-070-0"),
        pytest.param("+", id="rest-070-3"),
        pytest.param("+1.5h", id="rest-070-5"),
    ],
)
def test_bad_relative_is_none(text: str) -> None:
    assert parse_until(text, NOW) is None


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        pytest.param(1700000000.5, 1700000000.5, id="rest-106-1"),
        pytest.param("1700000000000", 1700000000.0, id="rest-106-5"),
    ],
)
def test_numbers_and_numeric_strings(value: object, expected: float) -> None:
    assert parse_until(value, NOW) == expected


def test_ms_threshold_is_exclusive() -> None:
    assert to_epoch(1e11) == 1e11
    assert to_epoch(1e11 + 1000) == 1e11 / 1000 + 1.0


def test_iso_with_z_and_offset_and_naive() -> None:
    expected = datetime(2026, 10, 24, 18, 0, tzinfo=UTC).timestamp()
    assert parse_until("2026-10-24T18:00:00Z", NOW) == expected
    assert parse_until("2026-10-24T18:00:00+00:00", NOW) == expected
    assert parse_until("2026-10-24T21:00:00+03:00", NOW) == expected
    assert to_epoch("2026-10-24T18:00:00") == datetime(2026, 10, 24, 18, 0).timestamp()  # noqa: DTZ001


@pytest.mark.parametrize(
    "value",
    [
        pytest.param(None, id="rest-107-0"),
        pytest.param("   ", id="rest-107-2"),
        pytest.param("garbage", id="rest-107-3"),
    ],
)
def test_empty_and_garbage_are_none(value: object) -> None:
    assert parse_until(value, NOW) is None
    assert to_epoch(value) is None


@pytest.mark.parametrize(
    "value",
    [
        pytest.param(True, id="rest-108-0"),
        pytest.param(math.nan, id="rest-108-2"),
        pytest.param("nan", id="rest-108-5"),
    ],
)
def test_bool_and_non_finite_are_none(value: object) -> None:
    assert to_epoch(value) is None
    assert parse_until(value, NOW) is None


def test_zero_is_a_real_epoch() -> None:
    assert to_epoch(0) == 0.0
    assert parse_until(0, NOW) == 0.0
    assert parse_until("0", NOW) == 0.0


def test_to_epoch_converts_ms_and_seconds() -> None:
    assert to_epoch(1_700_000_000) == 1_700_000_000.0
    assert to_epoch(1_700_000_000_000) == 1_700_000_000.0


@pytest.mark.parametrize(
    "value",
    [
        pytest.param("+" + "9" * 400 + "d", id="rest-320-1"),
        pytest.param("+٣h", id="rest-320-2"),
    ],
)
def test_odd_counts_are_none_not_errors(value: str) -> None:
    assert parse_until(value, NOW) is None


def test_whitespace_around_an_iso_time_is_ignored() -> None:
    assert parse_until(" 2026-10-24T18:00:00Z \n", NOW) == parse_until("2026-10-24T18:00:00Z", NOW)
