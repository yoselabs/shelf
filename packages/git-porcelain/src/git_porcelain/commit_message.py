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

__all__ = ["compose_message", "one_line", "with_trailers"]

_KEY: Final = re.compile(r"[A-Za-z][A-Za-z0-9-]*")
_TRAILER_LINE: Final = re.compile(r"[A-Za-z][A-Za-z0-9-]*: \S")


def one_line(text: str, cap: int = 300) -> str:
    """``text`` as one printable line of at most ``cap`` characters: each character of Unicode category C* becomes a space, then every
    run of whitespace (line and paragraph separators included) becomes one space."""
    kept = "".join(" " if unicodedata.category(char).startswith("C") else char for char in text)
    return " ".join(kept.split())[:cap].rstrip()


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
    """``subject``, a blank line, ``body_lines`` (each one line), a blank line, then ``trailers`` as the last paragraph, ending in a
    newline. A trailer key that is not a token, or whose value has nothing printable, raises ``ValueError``: a trailer is never
    dropped silently."""
    paragraphs = [one_line(subject)]
    if body_lines:
        paragraphs.append("\n".join(one_line(line) for line in body_lines))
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
