import datetime as dt
import time

from any_agent.reset_parse import RESET_LADDER_MIN, limit_until, parse_reset

T = dt.datetime(2026, 10, 25, 3, 0, tzinfo=dt.UTC).timestamp()


def test_an_iso_time_with_a_zone_is_kept():
    at, zone = parse_reset("Usage limit reached. Your limit will reset at 2026-10-25T14:49:00Z", T)
    assert (at, zone) == (dt.datetime(2026, 10, 25, 14, 49, tzinfo=dt.UTC).timestamp(), "UTC")


def test_retry_after_seconds():
    assert parse_reset("429 Retry-After: 120", T) == (T + 120, None)


def test_in_hours_and_minutes():
    assert parse_reset("try again in 2 hours 30 min", T)[0] == T + 2 * 3600 + 30 * 60
    assert parse_reset("in 5 hours", T)[0] == T + 5 * 3600


def test_a_time_in_the_past_or_far_off_is_not_a_reset_time():
    assert parse_reset("will reset at 2020-01-01 00:00:00Z", T) == (None, None)
    assert parse_reset("will reset at 2030-01-01 00:00:00Z", T) == (None, None)
    assert parse_reset(None, T) == (None, None)


def test_a_limit_without_a_stated_end_is_guessed_on_a_ladder():
    assert limit_until("rate limited", T, {}) == (T + RESET_LADDER_MIN[0] * 60, "guess", None)
    assert limit_until("rate limited", T, {}, guess_n=1)[0] == T + RESET_LADDER_MIN[1] * 60
    assert limit_until("rate limited", T, {}, guess_n=9)[0] == T + RESET_LADDER_MIN[-1] * 60


def test_the_vendors_usage_reading_or_the_lanes_soonest_window_comes_before_the_ladder():
    assert limit_until("x", T, {}, reset=lambda: T + 99) == (T + 99, "vendor", None)
    assert limit_until("x", T, {"limit_reset": T + 500}) == (T + 500, "guess", None)
    assert limit_until("x", T, {}, reset=lambda: None)[1] == "guess"


def test_try_again_at_on_a_day_the_clocks_change_keeps_the_offset_of_the_time_named(monkeypatch):
    monkeypatch.setenv("TZ", "Europe/Berlin")
    time.tzset()
    try:
        at, _ = parse_reset("try again at 5:50 AM", dt.datetime(2026, 10, 25, 0, 0, tzinfo=dt.UTC).timestamp())
        assert at is not None
        assert dt.datetime.fromtimestamp(at, dt.UTC).strftime("%H:%M") == "04:50"
    finally:
        monkeypatch.undo()
        time.tzset()


def test_codex_usage_limit_retry_suffixes_give_the_reset() -> None:
    wall = dt.datetime.fromtimestamp(T).astimezone().replace(tzinfo=None)
    later = (wall + dt.timedelta(hours=3)).replace(second=0, microsecond=0)
    clock = later.strftime("%I:%M %p").lstrip("0")
    assert parse_reset(f"You\u2019ve hit your usage limit. Try again at {clock}.", T)[0] == later.astimezone().timestamp()
    assert parse_reset("or try again in 3 hours 12 minutes.", T)[0] == T + 3 * 3600 + 12 * 60
    assert parse_reset("You\u2019ve hit your usage limit. Try again later.", T) == (None, None)


def test_codex_dated_retry_suffix_gives_the_reset() -> None:
    for day, stamp in ((26, "Oct 26th"), (31, "Oct 31st"), (2, "Nov 2nd"), (3, "Nov 3rd")):
        month = 10 if day > 25 else 11
        text = f"purchase more credits or try again at {stamp}, 2026 3:12 PM."
        assert parse_reset(text, T)[0] == time.mktime((2026, month, day, 15, 12, 0, 0, 0, -1))
    assert parse_reset("try again at Foo 26th, 2026 3:12 PM.", T) == (None, None)
    assert parse_reset("try again at Oct 26th, 2020 3:12 PM.", T) == (None, None)
