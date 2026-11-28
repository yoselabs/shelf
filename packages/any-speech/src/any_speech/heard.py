"""What a rendered line actually says: compare the words a Transcriber heard with the text it was meant to say.

A speech model sometimes misses its stop and reads a line, or its tail, twice; sometimes it skips words. Neither
shows in the waveform's level, only in the words. Ported from the perform voicebox's `heard.py`.
"""

from __future__ import annotations

import re
from difflib import SequenceMatcher

MIN_MATCH = 0.5  # word overlap below this: words skipped or invented (an ASR misspells names, so loose)
OVERRUN = 1.3  # heard this many times the script's words: a repeat or a ramble
REPEAT_RUN = 4  # a run of this many words heard twice, but written once, is a repeat
MIN_COMPARABLE = 5  # a line shorter than this has too few words to judge by overlap

_TAG = re.compile(r"\[[^\]]*\]")
_NOT_WORD = re.compile(r"[^\w]+")
_LATIN_OR_DIGIT = re.compile(r"[0-9a-z]")
_YO, _YE = chr(0x451), chr(0x435)  # Russian yo is read as ye


def spoken(text: str) -> str:
    """The words read aloud: the text without its [tags]."""
    return _TAG.sub("", text).strip()


def words(text: str) -> list[str]:
    """Spoken words only: no [tags], no punctuation, a Russian yo as ye, lower case."""
    return _NOT_WORD.sub(" ", _TAG.sub(" ", text).lower().replace(_YO, _YE)).split()


def runs(w: list[str]) -> list[str]:
    return [" ".join(w[i : i + REPEAT_RUN]) for i in range(len(w) - REPEAT_RUN + 1)]


def problem(text: str, heard: str) -> tuple[str | None, float]:
    """(what is wrong or None, word match 0..1) for a take that was meant to say `text`."""
    said, got = words(text), words(heard)
    match = SequenceMatcher(None, said, got).ratio() if said else 1.0
    written = runs(said)
    heard_runs = runs(got)
    twice = [r for r in set(heard_runs) if heard_runs.count(r) > max(1, written.count(r))]
    if twice:
        return f"repeats «{twice[0]}»", match
    if len(got) > OVERRUN * len(said) + 2:
        return f"says {len(got)} words for {len(said)}", match
    # An ASR writes numbers as digits and some names in Latin (2010, WhatsApp): no fair word match then.
    comparable = len(said) >= MIN_COMPARABLE and not _LATIN_OR_DIGIT.search(" ".join(got))
    if comparable and match < MIN_MATCH:
        return f"matches the text {match:.0%}", match
    return None, match
