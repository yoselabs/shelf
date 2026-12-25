from __future__ import annotations

import hashlib
import re
from typing import TYPE_CHECKING, Final

from any_printable import strip_ansi

if TYPE_CHECKING:
    from collections.abc import Mapping

URL: Final = re.compile(r"\bhttps?://\S+", re.IGNORECASE)
UUID: Final = re.compile(r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b", re.IGNORECASE)
SHA: Final = re.compile(r"\b[0-9a-f]{7,40}\b", re.IGNORECASE)
SESSION: Final = re.compile(r"\b(?:ref|ses|session|run|thread)[-_][A-Za-z0-9._-]+\b", re.IGNORECASE)
PATH: Final = re.compile(
    r"(?:[A-Za-z]:)?(?:[\\/][\w.@%+~-]+){2,}"
    r"|(?:[\w.@%+~-]+[\\/])+[\w.@%+~-]*\.[A-Za-z0-9]{1,8}\b"
)
QUOTED: Final = re.compile(r"`[^`]*`|\"[^\"]*\"|'[^']*'")
BRACES: Final = re.compile(r"\{[^{}]*\}")
NUMBER: Final = re.compile(r"\b\d+(?:\.\d+)?\b")
SPACE: Final = re.compile(r"\s+")
EDGE: Final = " :;,.-|/"
HASH_TAIL: Final = re.compile(r"#[0-9a-f]{8}$")
_CUT: Final = 8


def fingerprint(text: object, *, ids: Mapping[str, re.Pattern[str]] | None = None, tail: int = 120) -> str:
    raw = "" if text is None else str(text)
    if not raw.strip():
        return ""
    s = strip_ansi(raw).lower()
    s = URL.sub(" <url> ", s)
    s = PATH.sub(" <path> ", s)
    s = SESSION.sub(" <session> ", s)
    s = UUID.sub(" <id> ", s)
    s = SHA.sub(" <sha> ", s)
    for label, pattern in (ids or {}).items():
        s = pattern.sub(f" <{label}> ", s)
    s = QUOTED.sub(" <quoted> ", s)
    s = BRACES.sub(" <json> ", s)
    s = NUMBER.sub(" <n> ", s)
    s = SPACE.sub(" ", s).strip(EDGE)
    if len(s) > tail:
        s = s[: tail - _CUT].rstrip(EDGE) + "#" + hashlib.sha1(s.encode("utf-8"), usedforsecurity=False).hexdigest()[:_CUT]
    return s


def head(fp: str) -> str:
    return HASH_TAIL.sub("", fp)
