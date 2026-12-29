from __future__ import annotations

import json
import time
from pathlib import Path

import pytest

from timefmt import fmt_dur, fmt_utc, fmt_utc_human

_GOLDEN = json.loads((Path(__file__).parent / "golden" / "fmt_dur.json").read_text(encoding="utf-8"))["cases"]


@pytest.mark.parametrize(
    ("epoch", "machine", "human"),
    [
        pytest.param(-1, "1969-12-31T23:59:59Z", "1969-12-31 23:59:59 UTC", id="rest-128-1"),
        pytest.param(951782400, "2000-02-29T00:00:00Z", "2000-02-29 00:00:00 UTC", id="rest-128-4"),
        pytest.param(1700000000.999, "2023-11-14T22:13:20Z", "2023-11-14 22:13:20 UTC", id="rest-128-5"),
    ],
)
def test_utc_stamps(epoch: float, machine: str, human: str) -> None:
    assert fmt_utc(epoch) == machine
    assert fmt_utc_human(epoch) == human


def test_fractions_floor_to_the_whole_second() -> None:
    assert fmt_utc(-0.5) == "1969-12-31T23:59:59Z"
    assert fmt_utc(59.999) == "1970-01-01T00:00:59Z"


def test_local_timezone_and_clock_do_not_matter(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TZ", "Pacific/Auckland")
    time.tzset()
    monkeypatch.setattr(time, "time", lambda: 0.0)
    try:
        assert fmt_utc(1_764_756_000) == "2025-12-03T10:00:00Z"
    finally:
        monkeypatch.undo()
        time.tzset()


@pytest.mark.parametrize(
    ("ms", "expected"),
    [
        pytest.param(*_GOLDEN[0], id="rest-022-0"),
        pytest.param(*_GOLDEN[2], id="rest-022-2"),
        pytest.param(*_GOLDEN[3], id="rest-022-3"),
        pytest.param(*_GOLDEN[5], id="rest-022-5"),
        pytest.param(*_GOLDEN[6], id="rest-022-6"),
        pytest.param(*_GOLDEN[10], id="rest-022-10"),
        pytest.param(*_GOLDEN[11], id="rest-022-11"),
        pytest.param(*_GOLDEN[12], id="rest-022-12"),
        pytest.param(*_GOLDEN[15], id="rest-022-15"),
    ],
)
def test_fmt_dur_golden_table(ms: int, expected: str) -> None:
    assert fmt_dur(ms) == expected
