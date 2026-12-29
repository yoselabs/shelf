from __future__ import annotations

import re
from typing import TYPE_CHECKING, Final

from any_printable import one_line, title_line

if TYPE_CHECKING:
    from collections.abc import Iterable, Sequence

__all__ = ["AUTOSQUASH", "compose_message", "one_line", "title_line", "with_trailers"]

AUTOSQUASH: Final = frozenset({"fixup!", "squash!", "amend!", "reword!"})
_KEY: Final = re.compile(r"[A-Za-z][A-Za-z0-9-]*")
_TRAILER_LINE: Final = re.compile(r"[A-Za-z][A-Za-z0-9-]*: \S")


def _plain(subject: str) -> str:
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
    if not (head := _plain(one_line(subject))):
        msg = "a message needs a printable subject"
        raise ValueError(msg)
    paragraphs = [head]
    lines = [one_line(line) for line in body_lines]
    if "".join(lines):
        paragraphs.append("\n".join(lines).strip("\n"))
    if lines := _trailer_lines(trailers):
        paragraphs.append("\n".join(lines))
    return "\n\n".join(paragraphs) + "\n"


def with_trailers(message: str, trailers: Iterable[tuple[str, str]]) -> str:
    body = message.rstrip("\n")
    paragraphs = body.split("\n\n")
    lines = body.splitlines() if len(paragraphs) == 1 else paragraphs[-1].splitlines()
    held = set(lines)
    added = [line for line in _trailer_lines(trailers) if line not in held]
    if not added:
        return body + "\n"
    block = len(paragraphs) > 1 and all(_TRAILER_LINE.match(line) or line.startswith((" ", "\t")) for line in lines)
    return body + ("\n" if block else "\n\n") + "\n".join(added) + "\n"
