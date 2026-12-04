"""Messages written from untrusted text: one line each, trailers last and only from the caller's code."""

from __future__ import annotations

import pytest

from git_porcelain import compose_message, one_line, with_trailers


@pytest.mark.parametrize("sep", ["\n", "\r\n", " ", " ", "\x85", "\x1b", "​", "﻿"])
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
        compose_message("S", [], [("A", "​\n")])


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
