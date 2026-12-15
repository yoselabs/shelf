"""Printable text: the check, one line, a block and a title."""

from __future__ import annotations

import pytest
from hypothesis import given
from hypothesis import strategies as st

from any_printable import Unprintable, block, check, one_line, strip_ansi, title_line

HOSTILE = "a\x00b\x1b[31mc\u202ed\u2028e\ud800f\ue000g\u0378h\r\ni"


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("\x1b[31mred\x1b[0m", "red"),
        ("a\x1b[2J\x1b[1;5Hb\x1b[?25l", "ab"),
        ("a\x1b[1:2m\x1b[ q\x1b[0~b", "ab"),
        ("a\x1b]0;title\x07b", "ab"),
        ("a\x1b]0;title\x1b\\b", "ab"),
        ("a\x1b]0;unfinished\nsecret", "a"),
        ("a\x1b]0;multi\nline\x1bXtitle\x07b", "ab"),
        ("a\x1b@\x1bM\x1b_b", "ab"),
        ("a\x1bb", "a\x1bb"),
        ("\x1b", "\x1b"),
        ("plain café\n\ttext\x00", "plain café\n\ttext\x00"),
        ("", ""),
    ],
)
def test_strip_ansi_removes_sequences_and_preserves_other_text(text: str, expected: str) -> None:
    assert strip_ansi(text) == expected


@given(
    st.text(alphabet=st.characters(exclude_characters="\x1b")),
    st.sampled_from(["\x1b[31m", "\x1b[2J", "\x1b]0;title\x07", "\x1b]0;title\x1b\\", "\x1bM"]),
)
def test_strip_ansi_preserves_arbitrary_text_around_inserted_sequences(text: str, sequence: str) -> None:
    middle = len(text) // 2
    assert strip_ansi(text[:middle] + sequence + text[middle:]) == text
    assert strip_ansi(text) == text


def test_printable_views_remove_ansi_before_reducing_text() -> None:
    text = "\x1b[31mred\x1b[0m"
    assert one_line(text) == "red"
    assert block(text) == "red"
    assert title_line(text, 20) == "red"
    assert one_line("a\x1b") == "a"
    assert block("a\x1b]0;hidden\nsecret\x07b\nc") == "ab\nc"


def test_check_names_the_first_offender_and_lets_plain_whitespace_pass() -> None:
    assert check("a b\tc\nd") is None
    assert check(HOSTILE) == Unprintable(1, "\x00", "Cc")
    assert check("x\u202ey") == Unprintable(1, "\u202e", "Cf")


def test_one_line_turns_every_c_character_and_whitespace_run_into_one_space() -> None:
    assert one_line(HOSTILE) == "a bc d e f g h i"
    assert one_line("  lots \n of\u2029space  ") == "lots of space"


def test_one_line_caps_and_strips_the_right_edge() -> None:
    assert one_line("abc def", cap=4) == "abc"


def test_block_keeps_lines_and_bounded_indent_and_shortens() -> None:
    assert block("  a\x00b\n" + " " * 30 + "c") == "  a b\n" + " " * 20 + "c"
    assert block("a\nb", indent=0) == "a\nb"
    out = block("x" * 50, line=50, total=10)
    assert out == "x" * 10 + "\n[shortened]"


def test_title_line_cuts_at_a_word_with_an_ellipsis_and_never_cuts_the_tail() -> None:
    assert title_line("short", 20, " (#1)") == "short (#1)"
    assert title_line("alpha beta gamma", 12, " #9") == "alpha\u2026 #9"
    assert title_line("abcdefghijkl", 6) == "abcde\u2026"
    assert title_line("abcdefgh", 3, "x" * 10) == "a\u2026" + "x" * 10


@given(st.text(), st.integers(min_value=1, max_value=400))
def test_one_line_is_always_one_printable_line_within_its_cap(text: str, cap: int) -> None:
    got = one_line(text, cap)
    assert len(got) <= cap
    assert check(got) is None
    assert "\n" not in got and "\r" not in got and "\u2028" not in got
    assert got == got.strip()


@given(st.text(), st.integers(min_value=2, max_value=100), st.text(alphabet="abc #", max_size=5))
def test_title_line_fits_the_cap_and_keeps_the_tail(text: str, cap: int, tail: str) -> None:
    got = title_line(text, cap, tail)
    assert got.endswith(tail)
    assert len(got) <= max(cap, len(tail) + 2)
    assert check(got) is None
