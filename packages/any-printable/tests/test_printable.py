"""Printable text: the check, one line, a block and a title."""

from __future__ import annotations

from hypothesis import given
from hypothesis import strategies as st

from any_printable import Unprintable, block, check, one_line, title_line

HOSTILE = "a\x00b\x1b[31mc\u202ed\u2028e\ud800f\ue000g\u0378h\r\ni"


def test_check_names_the_first_offender_and_lets_plain_whitespace_pass() -> None:
    assert check("a b\tc\nd") is None
    assert check(HOSTILE) == Unprintable(1, "\x00", "Cc")
    assert check("x\u202ey") == Unprintable(1, "\u202e", "Cf")


def test_one_line_turns_every_c_character_and_whitespace_run_into_one_space() -> None:
    assert one_line(HOSTILE) == "a b [31mc d e f g h i"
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
