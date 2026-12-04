"""fmt_utc and fmt_utc_human: pure epoch-seconds stamps, plus the shared fmt_dur golden table."""

from __future__ import annotations

import json
import time
from pathlib import Path

import pytest
from timefmt import fmt_dur, fmt_utc, fmt_utc_human, to_epoch

_GOLDEN = json.loads((Path(__file__).parent / "golden" / "fmt_dur.json").read_text(encoding="utf-8"))["cases"]


@pytest.mark.parametrize(
    ("epoch", "machine", "human"),
    [
        (0, "1970-01-01T00:00:00Z", "1970-01-01 00:00:00 UTC"),
        (-1, "1969-12-31T23:59:59Z", "1969-12-31 23:59:59 UTC"),
        (1_764_756_000, "2025-12-03T10:00:00Z", "2025-12-03 10:00:00 UTC"),
        (951_782_399, "2000-02-28T23:59:59Z", "2000-02-28 23:59:59 UTC"),
        (951_782_400, "2000-02-29T00:00:00Z", "2000-02-29 00:00:00 UTC"),
        (1_700_000_000.999, "2023-11-14T22:13:20Z", "2023-11-14 22:13:20 UTC"),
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


def test_machine_stamp_round_trips_through_to_epoch() -> None:
    assert to_epoch(fmt_utc(1_764_756_000)) == 1_764_756_000


@pytest.mark.parametrize(("ms", "expected"), _GOLDEN)
def test_fmt_dur_golden_table(ms: int, expected: str) -> None:
    assert fmt_dur(ms) == expected
