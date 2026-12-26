from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

__all__ = ["Unprintable", "block", "check", "one_line", "strip_ansi", "title_line"]

_ELLIPSIS = "…"
_ANSI = re.compile(r"\x1b(?:\[[0-?]*[ -/]*[@-~]|\][\s\S]*?(?:\x07|\x1b\\|\Z)|[@-_])")


@dataclass(frozen=True)
class Unprintable:
    index: int
    char: str
    category: str


def _category(char: str) -> str:
    return unicodedata.category(char)


def check(text: str) -> Unprintable | None:
    for index, char in enumerate(text):
        category = _category(char)
        if category.startswith("C") and not char.isspace():
            return Unprintable(index, char, category)
    return None


def strip_ansi(text: str) -> str:
    return _ANSI.sub("", text)


def one_line(text: str, cap: int = 300) -> str:
    kept = "".join(" " if _category(char).startswith("C") else char for char in strip_ansi(text))
    return " ".join(kept.split())[:cap].rstrip()


def block(text: str, line: int = 2000, total: int = 20000, indent: int = 20) -> str:
    body = "\n".join(each[: len(each) - len(each.lstrip(" "))][:indent] + one_line(each, line) for each in strip_ansi(text).split("\n"))
    return body if len(body) <= total else body[:total].rstrip() + "\n[shortened]"


def title_line(text: str, cap: int, tail: str = "") -> str:
    flat, room = one_line(text, 10**6), max(cap - len(tail), 2)
    if len(flat) <= room:
        return flat + tail
    cut = flat[: room - 1]
    if flat[room - 1] != " " and " " in cut:
        cut = cut.rsplit(" ", 1)[0]
    return cut.rstrip() + _ELLIPSIS + tail
