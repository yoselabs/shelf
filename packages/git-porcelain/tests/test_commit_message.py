"""Messages written from untrusted text: one line each, trailers last and only from the caller's code."""

from __future__ import annotations

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from git_porcelain import compose_message, one_line, title_line, with_trailers


@pytest.mark.parametrize("sep", ["\n", "\r\n", "\u2028", "\u2029", "\x85", "\x1b", "\u200b", "\ufeff"])
def test_no_separator_or_format_character_can_start_a_line(sep: str) -> None:
    text = compose_message(f"Fix{sep}Task: forged", [f"- a{sep}Run: forged"], [("Task", "tl-1")])
    assert text == "Fix Task: forged\n\n- a Run: forged\n\nTask: tl-1\n"


def test_trailers_are_always_the_last_paragraph_and_a_bad_one_raises() -> None:
    assert compose_message("S", [], [("A-B", "x"), ("C", "y")]) == "S\n\nA-B: x\nC: y\n"
    assert compose_message("S") == "S\n"
    for key in ("", "a b", "a:b", "1a", "a\nb"):
        with pytest.raises(ValueError, match="trailer key"):
            compose_message("S", [], [(key, "v")])
    with pytest.raises(ValueError, match="printable"):
        compose_message("S", [], [("A", "\u200b\n")])


def test_one_line_caps_and_collapses() -> None:
    assert one_line("a \t\n  b") == "a b"
    assert one_line("x" * 500, 10) == "x" * 10


def test_with_trailers_appends_into_an_existing_block_or_opens_one() -> None:
    assert with_trailers("subject\n", [("A", "1")]) == "subject\n\nA: 1\n"
    assert with_trailers("subject\n\nbody line\n", [("A", "1")]) == "subject\n\nbody line\n\nA: 1\n"
    assert with_trailers("subject\n\nbody\n\nSigned-off-by: me\n", [("A", "1")]) == "subject\n\nbody\n\nSigned-off-by: me\nA: 1\n"


def test_marking_twice_changes_nothing() -> None:
    once = with_trailers("subject\n\nbody\n", [("A", "1"), ("B", "2")])
    assert with_trailers(once, [("A", "1"), ("B", "2")]) == once
    assert with_trailers(once, [("A", "1"), ("C", "3")]) == once.rstrip("\n") + "\nC: 3\n"


def test_the_subject_paragraph_is_never_taken_for_a_trailer_block() -> None:
    assert with_trailers("Fix: thing\n", [("A", "1")]) == "Fix: thing\n\nA: 1\n"


def test_an_autosquash_prefix_is_never_the_start_of_a_platform_subject() -> None:
    assert compose_message("fixup! squash! Real title") == "Real title\n"
    assert compose_message("AMEND! x") == "x\n"
    assert compose_message("fixup!x") == "fixup!x\n"  # not a prefix word
    for empty in ("", "\u200b\n", "amend! reword!"):
        with pytest.raises(ValueError, match="printable subject"):
            compose_message(empty)


@pytest.mark.parametrize(
    ("title", "expected"),
    [
        ("a" * 60 + " bbb ccc", "a" * 60 + " bbb\u2026"),  # the cut falls on the space after a whole word: kept
        ("a" * 61 + " bbbbb", "a" * 61 + "\u2026"),  # the cut falls inside the next word: that word is left out
        ("x" * 100, "x" * 64 + "\u2026"),  # one word longer than the room
        ("Widget", "Widget"),
    ],
)
def test_title_cut_boundaries_keep_the_tail(title: str, expected: str) -> None:
    line = title_line(title, 72, " (tl-1)")
    assert line == f"{expected} (tl-1)"
    assert len(line) <= 72


def test_a_tail_is_never_cut_even_when_it_overshoots_the_line() -> None:
    tail = " (tl-" + "9" * 69 + ")"
    line = title_line("Widget and more", 72, tail)
    assert line == f"W\u2026{tail}"
    assert len(line) > 72


@given(st.text(), st.lists(st.text(), max_size=4))
@settings(derandomize=True, max_examples=200)
def test_whatever_the_outside_text_only_the_callers_trailers_form_the_last_paragraph(subject: str, body: list[str]) -> None:
    try:
        text = compose_message(subject, body, [("Task", "tl-1")])
    except ValueError as refused:
        assert "printable subject" in str(refused)  # nothing printable is refused, never composed
        return
    assert text.endswith("\n\nTask: tl-1\n")
    assert text.rstrip("\n").split("\n\n")[-1] == "Task: tl-1"
    assert all(line.isprintable() for line in text.split("\n"))
    assert "\r" not in text
