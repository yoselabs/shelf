from __future__ import annotations

import re


class NoVersionError(Exception):
    pass


def set_json_version(text: str, new: str, after: int = 0) -> str:
    m = re.compile(r'("version"\s*:\s*")(?:[^"\\]|\\.)*(")').search(text, after)
    if not m:
        msg = "no version field to set"
        raise NoVersionError(msg)
    return text[: m.start()] + m.group(1) + new + m.group(2) + text[m.end() :]


def entry_offset(text: str, name: str) -> int | None:
    m = re.search(rf'"name"\s*:\s*"{re.escape(name)}"', text)
    return m.end() if m else None
