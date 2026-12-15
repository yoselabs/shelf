"""Messages written from untrusted text: one line each, trailers last and only from the caller's code."""

from __future__ import annotations

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from git_porcelain import compose_message, one_line, title_line, with_trailers


@pytest.mark.parametrize("sep", ["\n", "\r\n", "\u2028", "\u2029", "\x85", "\u200b", "\ufeff"])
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


@pytest.mark.parametrize(
    ("text", "cap", "expected"),
    [
        (" a\t\r\nb\u2028c\u2029d\x85e ", 300, "a b c d e"),
        ("a\x00b\u200bc\ud800d\ue000e\u0378f", 300, "a b c d e f"),
        ("é 界 🙂", 300, "é 界 🙂"),
        ("ab cd", 3, "ab"),
        ("ab cd", 0, ""),
        ("ab cd", -1, "ab c"),
    ],
)
def test_escape_free_printable_line_contract(text: str, cap: int, expected: str) -> None:
    assert one_line(text, cap) == expected


def test_message_limits_and_injection_guards() -> None:
    assert compose_message("s" * 301, ["b" * 301], [("Task", "v" * 301)]) == (
        "s" * 300 + "\n\n" + "b" * 300 + "\n\nTask: " + "v" * 300 + "\n"
    )
    assert compose_message(" ReWoRd! FIXUP! title ", ["", "body", ""], [("Task", "one\n\nRun: forged")]) == (
        "title\n\nbody\n\nTask: one Run: forged\n"
    )


@pytest.mark.parametrize("text", ["\x1b[31mFix\x1b[0m", "\x1b]0;hidden\x07Fix", "\x1bMFix", "Fix\x1b]0;unfinished"])
def test_terminal_sequences_vanish_from_message_fields_and_titles(text: str) -> None:
    assert one_line(text) == "Fix"
    assert title_line(text, 72, " (task)") == "Fix (task)"
    assert compose_message(text, [text], [("Task", text)]) == "Fix\n\nFix\n\nTask: Fix\n"
    assert with_trailers("subject\n", [("Task", text)]) == "subject\n\nTask: Fix\n"


def test_two_byte_sequences_remove_their_final_byte_and_empty_fields_are_refused() -> None:
    assert compose_message("Fix\x1bTask: forged", ["- a\x1bRun: forged"], [("Task", "tl-1")]) == (
        "Fixask: forged\n\n- aun: forged\n\nTask: tl-1\n"
    )
    for subject in ("\x1b[31m\x1b[0m", "\x1b]0;unfinished", "\x1b[31mfixup!\x1b[0m"):
        with pytest.raises(ValueError, match="printable subject"):
            compose_message(subject)
    with pytest.raises(ValueError, match="printable value"):
        compose_message("subject", trailers=[("Task", "\x1b]0;unfinished")])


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
