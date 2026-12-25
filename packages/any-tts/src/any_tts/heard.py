from __future__ import annotations

import re
from difflib import SequenceMatcher

MIN_MATCH = 0.5
OVERRUN = 1.3
REPEAT_RUN = 4
MIN_COMPARABLE = 5

_TAG = re.compile(r"\[[^\]]*\]")
_NOT_WORD = re.compile(r"[^\w]+")
_LATIN_OR_DIGIT = re.compile(r"[0-9a-z]")
_YO, _YE = chr(0x451), chr(0x435)


def spoken(text: str) -> str:
    return _TAG.sub("", text).strip()


def words(text: str) -> list[str]:
    return _NOT_WORD.sub(" ", _TAG.sub(" ", text).lower().replace(_YO, _YE)).split()


def runs(w: list[str]) -> list[str]:
    return [" ".join(w[i : i + REPEAT_RUN]) for i in range(len(w) - REPEAT_RUN + 1)]


def problem(text: str, heard: str) -> tuple[str | None, float]:
    said, got = words(text), words(heard)
    match = SequenceMatcher(None, said, got).ratio() if said else 1.0
    written = runs(said)
    heard_runs = runs(got)
    twice = [r for r in set(heard_runs) if heard_runs.count(r) > max(1, written.count(r))]
    if twice:
        return f"repeats «{twice[0]}»", match
    if len(got) > OVERRUN * len(said) + 2:
        return f"says {len(got)} words for {len(said)}", match
    comparable = len(said) >= MIN_COMPARABLE and not _LATIN_OR_DIGIT.search(" ".join(got))
    if comparable and match < MIN_MATCH:
        return f"matches the text {match:.0%}", match
    return None, match
