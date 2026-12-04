"""content-digest: one canonical hash for a JSON value, a text or a file.

``digest(value)`` hashes the value's canonical JSON (sorted keys, compact separators, UTF-8, non-ASCII kept):
the same data gives the same digest whatever the key order. A value JSON cannot say (a datetime, a set, bytes, NaN,
a non-string key) is refused with ``TypeError`` or ``ValueError``; nothing is coerced through ``str``, so a datetime
and its string never hash alike. ``digest_text(text)`` hashes the UTF-8 bytes.
``digest_bytes(data)`` hashes bytes as they are. ``digest_file(path)`` and ``digest_stream(stream)`` read in chunks,
so a large file is never held in memory.
``canonical_json(value)`` is the canonical JSON as bytes. ``canonical_json_ascii`` and ``digest_ascii`` are the same with non-ASCII
escaped as ``\\uXXXX`` (what ``json.dumps`` does by default), for a consumer whose stored digests are of that form.
``engine_digest(files)`` is the identity of an installed environment (see ``content_digest.engine``).
All are sha256, cut to ``length`` hex characters (default 12, at most 64; a full digest is ``length=64``).
"""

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
    """The canonical JSON of ``value`` as UTF-8 bytes: sorted keys, compact separators, non-ASCII kept, finite numbers only.

    A value JSON cannot say raises ``TypeError`` or ``ValueError`` (see the module docstring).
    """
    return _canonical(value, ensure_ascii=False)


def canonical_json_ascii(value: object) -> bytes:
    """:func:`canonical_json` with non-ASCII escaped as ``\\uXXXX`` (what ``json.dumps`` does by default): pure ASCII bytes."""
    return _canonical(value, ensure_ascii=True)


def digest(value: object, *, length: int = DEFAULT_LENGTH) -> str:
    """The first ``length`` hex characters of sha256 over the canonical JSON of ``value`` (``length=64``: the full lowercase hex)."""
    _check_length(length)
    return digest_bytes(canonical_json(value), length=length)


def digest_ascii(value: object, *, length: int = DEFAULT_LENGTH) -> str:
    """:func:`digest` over :func:`canonical_json_ascii`: differs from ``digest`` only for a value with non-ASCII text."""
    _check_length(length)
    return digest_bytes(canonical_json_ascii(value), length=length)


def digest_text(text: str, *, length: int = DEFAULT_LENGTH) -> str:
    """The first ``length`` hex characters of sha256 over ``text`` as UTF-8."""
    _check_length(length)
    return digest_bytes(text.encode("utf-8"), length=length)


def digest_bytes(data: bytes, *, length: int = DEFAULT_LENGTH) -> str:
    """The first ``length`` hex characters of sha256 over ``data``."""
    _check_length(length)
    return hashlib.sha256(data).hexdigest()[:length]


def digest_file(path: Path, *, length: int = DEFAULT_LENGTH) -> str:
    """The first ``length`` hex characters of sha256 over the bytes of the file at ``path``, read in 1 MiB chunks."""
    with path.open("rb") as f:
        return digest_stream(f, length=length)


def digest_stream(stream: IO[bytes], *, length: int = DEFAULT_LENGTH) -> str:
    """The first ``length`` hex characters of sha256 over what ``stream`` yields from where it stands to its end, read in 1 MiB chunks.

    The stream is left at its end; the caller rewinds it (``seek``) if it needs the bytes again.
    """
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
    """json.dumps turns 1 into "1" and so would hash {1: x} like {"1": x}; refuse every non-string key."""
    if isinstance(value, dict):
        for key, item in value.items():
            if not isinstance(key, str):
                message = f"JSON object key must be str, got {type(key).__name__}"
                raise TypeError(message)
            _check_keys(item)
    elif isinstance(value, (list, tuple)):
        for item in value:
            _check_keys(item)
