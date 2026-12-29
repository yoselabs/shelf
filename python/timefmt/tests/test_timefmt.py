from __future__ import annotations

import pytest

from timefmt import fmt_dur, fmt_until, human_count


@pytest.mark.parametrize(
    ("ms", "expected"),
    [
        (500, "500ms"),
        (7999, "7s"),
    ],
)
def test_fmt_dur(ms: int, expected: str) -> None:
    assert fmt_dur(ms) == expected


def test_fmt_until_defaults_to_the_current_time(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("timefmt.time.time", lambda: 100.0)
    assert fmt_until(100.0 + 3 * 3600) == "3h00m"
    assert fmt_until(100.5) == "now"


def test_human_count_rounds_up_into_millions() -> None:
    assert human_count(999_500) == "1.0M"
    assert human_count(999_499) == "999k"
    assert human_count(999.9) == "999"
