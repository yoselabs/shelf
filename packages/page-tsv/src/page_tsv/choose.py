"""Output-format policy for a CLI: one decision from the flag, the environment, the terminal and the result's shape.

Three formats name three readers: ``TEXT`` for a person at a terminal, ``TSV`` for an agent reading a table
(lean-wire's line-oriented codec), ``JSON`` for code reading a nested result. The caller supplies every
input (nothing is read from ``os`` or ``sys`` here) and renders ``TEXT`` itself: wording is the caller's.
"""

from __future__ import annotations

import json
from enum import StrEnum


class OutputFormat(StrEnum):
    TEXT = "text"
    JSON = "json"
    TSV = "tsv"


def parse_format(text: str) -> OutputFormat:
    """The format named ``text``; raises ``ValueError`` listing the accepted names otherwise."""
    try:
        return OutputFormat(text)
    except ValueError:
        accepted = ", ".join(each.value for each in OutputFormat)
        msg = f"unknown output format {text!r} (accepted: {accepted})"
        raise ValueError(msg) from None


def choose_format(*, flag: str | None, env: str | None, tty: bool, tabular: bool) -> OutputFormat:
    """Flag, then non-empty ``env``, then detection: a terminal gets TEXT, a capture gets TSV for a table and JSON otherwise.

    A flag wins even over an invalid ``env`` (the env is not parsed then); an invalid winner raises ``ValueError``.
    ``flag`` and ``env`` are raw text, so there is one validation point and one error message.
    """
    chosen = flag or env
    if chosen:
        return parse_format(chosen)
    if tty:
        return OutputFormat.TEXT
    return OutputFormat.TSV if tabular else OutputFormat.JSON


def encode_document(value: object) -> str:
    """One complete JSON document and a newline; Unicode kept, control characters escaped."""
    return json.dumps(value, ensure_ascii=False, sort_keys=True) + "\n"
