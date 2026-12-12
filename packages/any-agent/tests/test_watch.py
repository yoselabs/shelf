"""The idle watchdog and the turn rules, on a clock the test drives."""

import pytest

from any_agent import events as ev
from any_agent.watch import ANSWER_GRACE_S, LONG_GAP_S, SLEEP_GAP_S, Limits, Turn, Watchdog


class Clock:
    def __init__(self) -> None:
        self.t = 0.0

    def __call__(self) -> float:
        return self.t


def walk(c, w, to, step=10.0):
    """Advance the clock to `to`, polling every `step` seconds (poll() reads a bigger jump as a suspended machine); -> the last poll."""
    got = w.poll()
    while c.t < to:
        c.t = min(to, c.t + step)
        got = w.poll()
    return got


def test_no_line_within_the_first_event_deadline_is_hung():
    c = Clock()
    w = Watchdog(10, 100, clock=c)
    assert walk(c, w, 5) is None
    assert walk(c, w, 11) == "first_event"
    assert w.describe() == "no activity for 11 s (limit 10 s)"
    c.t = 12
    w.touch()
    assert w.poll() == "first_event"  # sticky


def test_silence_after_the_first_line_is_hung():
    c = Clock()
    w = Watchdog(10, 100, clock=c)
    w.touch()
    assert walk(c, w, 99) is None
    assert walk(c, w, 101) == "silence"
    assert w.describe() == "no activity for 101 s (limit 100 s)"


def test_a_suspended_machine_is_not_silence():
    c = Clock()
    w = Watchdog(10, 100, clock=c)
    w.touch()
    c.t = 5
    w.poll()
    c.t = 5 + SLEEP_GAP_S + 1000  # the laptop slept
    assert w.poll() is None
    assert w.idle_s == 5
    assert walk(c, w, c.t + 94) is None
    assert walk(c, w, c.t + 1) == "silence"
    assert w.describe() == "no activity for 100 s (limit 100 s)"


def test_a_long_gap_is_kept_and_the_beat_is_at_most_every_30_s():
    c, beats = Clock(), []
    w = Watchdog(10, 10_000, clock=c, beat=beats.append, wall=lambda: 7.0)
    w.touch()
    c.t = 10
    w.touch()
    c.t = 10 + LONG_GAP_S + 1
    w.touch()
    assert w.gaps == [LONG_GAP_S + 1.0]
    assert beats == [7.0, 7.0]


def test_a_final_message_then_the_grace_is_an_answer():
    c = Clock()
    t = Turn(5, clock=c)
    t.apply([ev.Msg(text="done")])
    c.t = 4
    assert t.verdict(Watchdog(10, 100, clock=c)) is None
    c.t = 5
    assert t.verdict(Watchdog(10, 100, clock=c)) == "answer"


def test_a_later_event_reopens_the_turn():
    c = Clock()
    t = Turn(5, clock=c)
    t.apply([ev.TurnDone(usage=None)])
    t.apply([ev.Think(text="more")])
    c.t = 50
    assert t.verdict(Watchdog(10, 100, clock=c)) is None


def test_the_default_grace_is_two_minutes():
    assert Turn().grace_s == ANSWER_GRACE_S == 120


@pytest.mark.parametrize(("harness", "limit"), [("codex", 2400), ("claude", 600), ("opencode", 900), ("pi", 900), ("unknown", 900)])
def test_silence_expires_at_the_harness_limit(harness, limit):
    limits = Limits.for_harness(harness)
    c = Clock()
    w = Watchdog(limits.first_event_s, limits.silence_s, clock=c)
    w.touch()
    assert walk(c, w, limit - 1) is None
    assert walk(c, w, limit) == "silence"
    assert w.describe() == f"no activity for {limit} s (limit {limit} s)"


def test_first_event_limit_applies_only_before_activity():
    c = Clock()
    limits = Limits.for_harness("codex")
    w = Watchdog(limits.first_event_s, limits.silence_s, clock=c)
    assert walk(c, w, 119) is None
    assert walk(c, w, 120) == "first_event"
    c = Clock()
    w = Watchdog(limits.first_event_s, limits.silence_s, clock=c)
    walk(c, w, 119)
    w.touch()
    assert walk(c, w, 1800) is None
