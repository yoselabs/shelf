from __future__ import annotations

import hashlib
import json
from typing import IO, TYPE_CHECKING

if TYPE_CHECKING:
    from pathlib import Path

from content_digest.engine import UnhashedFileError, engine_digest, installed_digest, installed_files

__all__ = [
    "UnhashedFileError",
    "canonical_json",
    "canonical_json_ascii",
    "digest",
    "digest_ascii",
    "digest_bytes",
    "digest_file",
    "digest_stream",
    "digest_text",
    "engine_digest",
    "installed_digest",
    "installed_files",
]

DEFAULT_LENGTH = 12
_CHUNK = 1 << 20
_MAX_LENGTH = 64


def canonical_json(value: object) -> bytes:
    return _canonical(value, ensure_ascii=False)


def canonical_json_ascii(value: object) -> bytes:
    return _canonical(value, ensure_ascii=True)


def digest(value: object, *, length: int = DEFAULT_LENGTH) -> str:
    _check_length(length)
    return digest_bytes(canonical_json(value), length=length)


def digest_ascii(value: object, *, length: int = DEFAULT_LENGTH) -> str:
    _check_length(length)
    return digest_bytes(canonical_json_ascii(value), length=length)


def digest_text(text: str, *, length: int = DEFAULT_LENGTH) -> str:
    _check_length(length)
    return digest_bytes(text.encode("utf-8"), length=length)


def digest_bytes(data: bytes, *, length: int = DEFAULT_LENGTH) -> str:
    _check_length(length)
    return hashlib.sha256(data).hexdigest()[:length]


def digest_file(path: Path, *, length: int = DEFAULT_LENGTH) -> str:
    with path.open("rb") as f:
        return digest_stream(f, length=length)


def digest_stream(stream: IO[bytes], *, length: int = DEFAULT_LENGTH) -> str:
    _check_length(length)
    h = hashlib.sha256()
    while chunk := stream.read(_CHUNK):
        h.update(chunk)
    return h.hexdigest()[:length]


def _canonical(value: object, *, ensure_ascii: bool) -> bytes:
    _check_keys(value)
    return json.dumps(value, sort_keys=True, ensure_ascii=ensure_ascii, separators=(",", ":"), allow_nan=False).encode("utf-8")


def _check_length(length: int) -> None:
    if not 1 <= length <= _MAX_LENGTH:
        message = f"length must be 1..{_MAX_LENGTH}, got {length}"
        raise ValueError(message)


def _check_keys(value: object) -> None:
    if isinstance(value, dict):
        for key, item in value.items():
            if not isinstance(key, str):
                message = f"JSON object key must be str, got {type(key).__name__}"
                raise TypeError(message)
            _check_keys(item)
    elif isinstance(value, (list, tuple)):
        for item in value:
            _check_keys(item)
