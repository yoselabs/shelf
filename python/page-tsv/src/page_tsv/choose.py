from __future__ import annotations

import json
from enum import StrEnum


class OutputFormat(StrEnum):
    TEXT = "text"
    JSON = "json"
    TSV = "tsv"


def parse_format(text: str) -> OutputFormat:
    try:
        return OutputFormat(text)
    except ValueError:
        accepted = ", ".join(each.value for each in OutputFormat)
        msg = f"unknown output format {text!r} (accepted: {accepted})"
        raise ValueError(msg) from None


def choose_format(*, flag: str | None, env: str | None, tty: bool, tabular: bool) -> OutputFormat:
    chosen = flag or env
    if chosen:
        return parse_format(chosen)
    if tty:
        return OutputFormat.TEXT
    return OutputFormat.TSV if tabular else OutputFormat.JSON


def encode_document(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True) + "\n"
