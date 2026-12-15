"""Untrusted text made safe to print: find what is not printable, or reduce text to one line, a block or a title."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

__all__ = ["Unprintable", "block", "check", "one_line", "strip_ansi", "title_line"]

_ELLIPSIS = "…"
_ANSI = re.compile(r"\x1b(?:\[[0-?]*[ -/]*[@-~]|\][\s\S]*?(?:\x07|\x1b\\|\Z)|[@-_])")


@dataclass(frozen=True)
class Unprintable:
    """The first character of a text that is not printable: where it is and its Unicode category (``Cc``, ``Cf``, ...)."""

    index: int
    char: str
    category: str


def _category(char: str) -> str:
    return unicodedata.category(char)


def check(text: str) -> Unprintable | None:
    """``None`` when no character of ``text`` is in a ``C*`` category (space, tab and newline are not); else the first."""
    for index, char in enumerate(text):
        category = _category(char)
        if category.startswith("C") and not char.isspace():
            return Unprintable(index, char, category)
    return None


def strip_ansi(text: str) -> str:
    """Remove CSI, OSC (BEL/ST or end-of-text terminated), and two-byte ESC @-_ sequences; keep other text."""
    return _ANSI.sub("", text)


def one_line(text: str, cap: int = 300) -> str:
    """``text`` as one printable line of at most ``cap`` characters.

    ANSI sequences vanish. Every remaining control, format, surrogate, private-use or unassigned character becomes a space,
    then every run of whitespace (line and paragraph separators included) one.
    """
    kept = "".join(" " if _category(char).startswith("C") else char for char in strip_ansi(text))
    return " ".join(kept.split())[:cap].rstrip()


def block(text: str, line: int = 2000, total: int = 20000, indent: int = 20) -> str:
    """``text`` for a terminal: each line through :func:`one_line` (at most ``line`` characters), its leading spaces
    kept up to ``indent``, at most ``total`` characters in all (a longer one ends in ``[shortened]``)."""
    body = "\n".join(each[: len(each) - len(each.lstrip(" "))][:indent] + one_line(each, line) for each in strip_ansi(text).split("\n"))
    return body if len(body) <= total else body[:total].rstrip() + "\n[shortened]"


def title_line(text: str, cap: int, tail: str = "") -> str:
    """``text`` as one printable line that, with ``tail``, fits ``cap`` characters.

    A longer one is cut at a word boundary and ends in an ellipsis (a single word longer than the room is cut, then the
    ellipsis). ``tail`` is never cut: one so long that fewer than 2 characters of room are left still follows 2 of the
    text, so the line then exceeds ``cap``.
    """
    flat, room = one_line(text, 10**6), max(cap - len(tail), 2)
    if len(flat) <= room:
        return flat + tail
    cut = flat[: room - 1]
    if flat[room - 1] != " " and " " in cut:
        cut = cut.rsplit(" ", 1)[0]
    return cut.rstrip() + _ELLIPSIS + tail
