from __future__ import annotations

import re

from content_digest import digest_text

_UNSAFE = re.compile(r"[^A-Za-z0-9_.-]+")
_READABLE = 48


def keyfile(key: str) -> str:
    if not key:
        msg = "key must not be empty"
        raise ValueError(msg)
    slug = _UNSAFE.sub("_", key).strip("._-")[:_READABLE] or "key"
    return f"{slug}-{digest_text(key, length=16)}"
