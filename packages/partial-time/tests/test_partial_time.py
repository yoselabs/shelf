from __future__ import annotations

from datetime import UTC, date, datetime, timedelta, timezone

import pytest
from partial_time import format_interval, interval


def _dt(year: int, month: int, day: int, hour: int = 0, *, second: int = 0) -> datetime:
    return datetime(year, month, day, hour, 0, second)  # noqa: DTZ001


@pytest.mark.parametrize(
    ("value", "lo", "hi"),
    [
        pytest.param("2026", _dt(2026, 1, 1), _dt(2027, 1, 1), id="rest-037-0"),
        pytest.param("2026-12", _dt(2026, 12, 1), _dt(2027, 1, 1), id="rest-037-2"),
        pytest.param("2026-07-09", _dt(2026, 7, 9), _dt(2026, 7, 10), id="rest-037-3"),
        pytest.param("2026-07-09T13:00:00+03:00", _dt(2026, 7, 9, 10), _dt(2026, 7, 9, 10, second=1), id="rest-037-5"),
        pytest.param("2026-07-09 10:00", _dt(2026, 7, 9, 10), _dt(2026, 7, 9, 10, second=1), id="rest-037-6"),
        pytest.param(" 2026-07 ", _dt(2026, 7, 1), _dt(2026, 8, 1), id="rest-037-7"),
        pytest.param(date(2026, 7, 9), _dt(2026, 7, 9), _dt(2026, 7, 10), id="rest-037-8"),
        pytest.param(
            datetime(2026, 7, 9, 13, tzinfo=timezone(timedelta(hours=3))),
            _dt(2026, 7, 9, 10),
            _dt(2026, 7, 9, 10, second=1),
            id="rest-037-10",
        ),
        pytest.param(
            datetime(2026, 7, 9, 10, 0, 0, 999999, tzinfo=UTC), _dt(2026, 7, 9, 10), _dt(2026, 7, 9, 10, second=1), id="rest-037-11"
        ),
    ],
)
def test_a_value_is_the_span_it_names(value: object, lo: datetime, hi: datetime) -> None:
    assert interval(value) == (lo, hi)


@pytest.mark.parametrize(
    "value",
    [
        pytest.param("", id="rest-056-0"),
        pytest.param("2026-13", id="rest-056-2"),
        pytest.param("2026-07-09Tnope", id="rest-056-5"),
        pytest.param(None, id="rest-056-6"),
    ],
)
def test_anything_else_is_not_a_time(value: object) -> None:
    assert interval(value) is None


@pytest.mark.parametrize(
    "text",
    [
        pytest.param("2026", id="rest-132-0"),
        pytest.param("2026-12", id="rest-132-2"),
        pytest.param("2026-07-09", id="rest-132-4"),
        pytest.param("2026-07-09T10:00:00Z", id="rest-132-5"),
    ],
)
def test_format_writes_the_precision_the_width_says(text: str) -> None:
    span = interval(text)
    assert span is not None
    assert format_interval(*span) == text
