"""Commit messages written by platform code from text it does not trust.

Text from outside (a task title, a branch's commit subject, an agent's answer) is turned into ONE printable line before it enters a
message: a control, format, surrogate, private-use or unassigned character, and every line or paragraph separator, becomes a space, so
no input can add a line, a paragraph or a trailer. Trailers are only ever the message's last paragraph, written by the caller's code,
never by the model: a convention that depends on a model typing a line is not a mechanism.
"""

from __future__ import annotations

import re
import unicodedata
from typing import TYPE_CHECKING, Final

if TYPE_CHECKING:
    from collections.abc import Iterable, Sequence

__all__ = ["AUTOSQUASH", "compose_message", "one_line", "title_line", "with_trailers"]

#: Subject prefixes ``git rebase --autosquash`` acts on: a commit that starts with one is folded into another commit.
AUTOSQUASH: Final = frozenset({"fixup!", "squash!", "amend!", "reword!"})
_KEY: Final = re.compile(r"[A-Za-z][A-Za-z0-9-]*")
_TRAILER_LINE: Final = re.compile(r"[A-Za-z][A-Za-z0-9-]*: \S")


def one_line(text: str, cap: int = 300) -> str:
    """``text`` as one printable line of at most ``cap`` characters: each character of Unicode category C* becomes a space, then every
    run of whitespace (line and paragraph separators included) becomes one space."""
    kept = "".join(" " if unicodedata.category(char).startswith("C") else char for char in text)
    return " ".join(kept.split())[:cap].rstrip()


def _plain(subject: str) -> str:
    """``subject`` without leading autosquash words, in any case (``fixup! squash! x`` is ``x``): ``one_line`` text only."""
    while (word := subject.split(" ", 1)[0].lower()) in AUTOSQUASH:
        subject = subject[len(word) :].lstrip()
    return subject


def title_line(text: str, cap: int, tail: str = "") -> str:
    """``text`` as one printable line that, with ``tail``, fits ``cap`` characters: a longer one is cut at a word boundary and ends in
    an ellipsis (one word longer than the room is cut, then the ellipsis). ``tail`` is never cut: one so long that fewer than 2
    characters of room are left still follows 2 of the text, so the line then exceeds ``cap``."""
    line, room = one_line(text, 10**6), max(cap - len(tail), 2)
    if len(line) <= room:
        return line + tail
    cut = line[: room - 1]
    if line[room - 1] != " " and " " in cut:
        cut = cut.rsplit(" ", 1)[0]
    return cut.rstrip() + "\u2026" + tail


def _trailer_lines(trailers: Iterable[tuple[str, str]]) -> list[str]:
    lines = []
    for key, value in trailers:
        if _KEY.fullmatch(key) is None:
            msg = f"not a trailer key: {key!r}"
            raise ValueError(msg)
        line = one_line(value)
        if not line:
            msg = f"trailer {key} has no printable value"
            raise ValueError(msg)
        lines.append(f"{key}: {line}")
    return lines


def compose_message(subject: str, body_lines: Sequence[str] = (), trailers: Iterable[tuple[str, str]] = ()) -> str:
    """``subject`` (one line, with leading autosquash words dropped: a platform commit is never folded into another by a rebase),
    a blank line, ``body_lines`` (each one line), a blank line, then ``trailers`` as the last paragraph, ending in a
    newline. A subject with nothing printable left, a trailer key that is not a token, or a trailer value with nothing printable
    raises ``ValueError``: nothing is dropped or invented silently."""
    if not (head := _plain(one_line(subject))):
        msg = "a message needs a printable subject"
        raise ValueError(msg)
    paragraphs = [head]
    lines = [one_line(line) for line in body_lines]
    if "".join(lines):
        paragraphs.append("\n".join(lines).strip("\n"))  # an empty line is a paragraph break, never the block's edge
    if lines := _trailer_lines(trailers):
        paragraphs.append("\n".join(lines))
    return "\n\n".join(paragraphs) + "\n"


def with_trailers(message: str, trailers: Iterable[tuple[str, str]]) -> str:
    """``message`` with ``trailers`` appended: into its last paragraph when that is already a trailer block (never the first
    paragraph, which is the subject), else as a new last paragraph. A trailer line the message already holds is not repeated, so
    marking a commit twice (a retry after a crash) changes nothing. The body is kept as it is."""
    body = message.rstrip("\n")
    paragraphs = body.split("\n\n")
    lines = body.splitlines() if len(paragraphs) == 1 else paragraphs[-1].splitlines()
    held = set(lines)
    added = [line for line in _trailer_lines(trailers) if line not in held]
    if not added:
        return body + "\n"
    block = len(paragraphs) > 1 and all(_TRAILER_LINE.match(line) or line.startswith((" ", "\t")) for line in lines)
    return body + ("\n" if block else "\n\n") + "\n".join(added) + "\n"
