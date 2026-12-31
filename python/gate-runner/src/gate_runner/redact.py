from __future__ import annotations

import os
import re
from typing import TYPE_CHECKING

from child_env import CREDENTIAL_MARKERS, CREDENTIAL_NAMES, CREDENTIAL_PREFIXES

if TYPE_CHECKING:
    from collections.abc import Mapping

__all__ = ["redact"]

MASK = "***"
MIN_SECRET = 8
_SHAPES = re.compile(
    r"(?:gh[opsur]_|github_pat_)[A-Za-z0-9_]{20,}"
    r"|sk-[A-Za-z0-9_-]{20,}"
    r"|(?:AKIA|ASIA)[0-9A-Z]{16}"
    r"|xox[abprs]-[A-Za-z0-9-]{10,}"
    r"|eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{5,}"
)
_ASSIGNED = re.compile(r"(?i)\b((?:authorization|bearer|token|secret|passw(?:or)?d|api[_-]?key)\w*\s*[:=]\s*)(?:bearer\s+)?\S+")
_URL_USERINFO = re.compile(r"(\b[a-zA-Z][a-zA-Z0-9+.-]*://)[^\s/?#]*@")


def _is_credential(name: str) -> bool:
    upper = name.upper()
    return upper.startswith(CREDENTIAL_PREFIXES) or upper in CREDENTIAL_NAMES or any(marker in upper for marker in CREDENTIAL_MARKERS)


def redact(text: str, env: Mapping[str, str] | None = None) -> str:
    source = os.environ if env is None else env
    for name, value in source.items():
        if len(value) >= MIN_SECRET and _is_credential(name):
            text = text.replace(value, MASK)
    text = _SHAPES.sub(MASK, text)
    text = _ASSIGNED.sub(lambda found: found.group(1) + MASK, text)
    return _URL_USERINFO.sub(rf"\1{MASK}@", text)
