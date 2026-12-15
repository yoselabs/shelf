"""Commit messages written by platform code from text it does not trust.

Text from outside (a task title, a branch's commit subject, an agent's answer) is turned into ONE printable line before it enters a
message: ANSI sequences vanish; a control, format, surrogate, private-use or unassigned character, and every line or paragraph
separator, becomes a space, so no input can add a line, a paragraph or a trailer. Trailers are only ever the message's last
paragraph, written by the caller's code,
never by the model: a convention that depends on a model typing a line is not a mechanism.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, Final

from any_printable import one_line, title_line

if TYPE_CHECKING:
    from collections.abc import Iterable, Sequence

__all__ = ["AUTOSQUASH", "compose_message", "one_line", "title_line", "with_trailers"]

#: Subject prefixes ``git rebase --autosquash`` acts on: a commit that starts with one is folded into another commit.
AUTOSQUASH: Final = frozenset({"fixup!", "squash!", "amend!", "reword!"})
_KEY: Final = re.compile(r"[A-Za-z][A-Za-z0-9-]*")
_TRAILER_LINE: Final = re.compile(r"[A-Za-z][A-Za-z0-9-]*: \S")


def _plain(subject: str) -> str:
    """``subject`` without leading autosquash words, in any case (``fixup! squash! x`` is ``x``): ``one_line`` text only."""
    while (word := subject.split(" ", 1)[0].lower()) in AUTOSQUASH:
        subject = subject[len(word) :].lstrip()
    return subject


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
