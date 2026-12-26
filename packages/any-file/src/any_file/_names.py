from __future__ import annotations

import fnmatch
import re
from pathlib import PurePosixPath
from typing import cast

from anyascii import anyascii

_UNSAFE = re.compile(r"[^a-z0-9]+")

DEFAULT_SLUG_LENGTH = 48


def slugify(text: str, *, max_length: int = DEFAULT_SLUG_LENGTH, fallback: str = "untitled") -> str:
    ascii_text = cast("str", anyascii(text))
    collapsed = _UNSAFE.sub("-", ascii_text.lower()).strip("-")
    return (collapsed[:max_length].rstrip("-") or fallback)[:max_length]


SECRET_NAME_PATTERNS: tuple[str, ...] = (
    ".env",
    ".env.*",
    ".envrc",
    "*.pem",
    "*.key",
    "credentials",
    "credentials.json",
    "client_secret*.json",
    ".npmrc",
    ".pypirc",
    ".netrc",
    ".git-credentials",
    "id_rsa",
    "id_dsa",
    "id_ecdsa",
    "id_ecdsa_sk",
    "id_ed25519",
    "id_ed25519_sk",
)


def secret_pattern(path: str) -> str | None:
    name = PurePosixPath(path).name.lower()
    return next((pattern for pattern in SECRET_NAME_PATTERNS if fnmatch.fnmatchcase(name, pattern)), None)
