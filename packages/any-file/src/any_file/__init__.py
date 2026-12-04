"""What a file's name and bytes say: safe names, contained paths, binary sniff, media type.

- :func:`safe_name` — a bare basename, NFC, or :class:`UnsafeNameError`.
- :func:`resolve_within` — a reference resolved under a root, or :class:`PathEscapeError`.
- :func:`path_key` — a path as the text key a map or store holds it under: absolute, symlinks resolved.
- :func:`looks_binary` — a NUL byte in the first 8 KiB.
- :func:`name_collision` — the existing name equal only after case folding and NFC.
- :func:`media_type` — the caller's media type, else one read off the name from a table
  this module owns. Never the host's ``/etc/mime.types``: a slim container has none, so
  ``.xlsx`` and ``.docx`` came back unknown there and were refused.
- :func:`slugify` — a transliterated lowercase hyphenated slug for a name a program mints.
- :func:`read_head` / :func:`read_tail` — bounded reads of a file's first or last bytes as text, never creating it.
- :func:`repo_path` / :func:`unsafe_path` / :func:`dot_git` — a proposed repo-relative path checked, the cause named.
- :func:`empty_dir` / :func:`ensure_private_dir` — a directory an untrusted program writes in, emptied or made 0700 safely.
- :func:`secret_pattern` — the conventional secret-file pattern a name matches, if any.
"""

from __future__ import annotations

import functools
import mimetypes
import os
import unicodedata
from pathlib import Path

from any_file._dirs import UnsafeEmptyError, empty_dir, ensure_private_dir
from any_file._errors import AnyFileError, PathEscapeError, UnsafeNameError
from any_file._media_types import MEDIA_TYPES as _MEDIA_TYPES
from any_file._names import DEFAULT_SLUG_LENGTH, SECRET_NAME_PATTERNS, secret_pattern, slugify
from any_file._paths import resolve_within
from any_file._reading import Head, Tail, read_head, read_tail
from any_file._repo_path import MAX_PATH_BYTES, UnsafeRepoPathError, dot_git, repo_path, unsafe_path
from any_file._repo_path_cause import RepoPathCause

_SNIFF_BYTES = 8192
OCTET_STREAM = "application/octet-stream"

#: The types Python's built-in table lacks (3.11/3.12) and a document store meets. Added to
#: an isolated table, so the answer is the same on a laptop and in ``python:3.12-slim``.
REGISTERED_TYPES: dict[str, str] = {
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ".pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    ".odt": "application/vnd.oasis.opendocument.text",
    ".ods": "application/vnd.oasis.opendocument.spreadsheet",
    ".odp": "application/vnd.oasis.opendocument.presentation",
    ".odg": "application/vnd.oasis.opendocument.graphics",
    ".epub": "application/epub+zip",
    ".rtf": "application/rtf",
    ".jsonl": "application/x-ndjson",
    ".ndjson": "application/x-ndjson",
    ".yaml": "application/yaml",
    ".yml": "application/yaml",
    ".toml": "application/toml",
    ".md": "text/markdown",
    ".markdown": "text/markdown",
    ".log": "text/plain",
    ".ics": "text/calendar",
    ".vtt": "text/vtt",
    ".eml": "message/rfc822",
    ".m4a": "audio/mp4",
    ".aac": "audio/aac",
    ".flac": "audio/flac",
    ".ogg": "audio/ogg",
    ".oga": "audio/ogg",
    ".weba": "audio/webm",
    ".webp": "image/webp",
    ".heif": "image/heif",
    ".heic": "image/heic",
    ".avif": "image/avif",
    ".tiff": "image/tiff",
    ".tif": "image/tiff",
    ".bmp": "image/bmp",
    ".mkv": "video/x-matroska",
    ".m4v": "video/x-m4v",
    ".avi": "video/x-msvideo",
    ".3gp": "video/3gpp",
    ".zip": "application/zip",
    ".7z": "application/x-7z-compressed",
    **_MEDIA_TYPES,
}

#: Media types beside every ``text/*`` that decode as text.
TEXT_MEDIA_TYPES: frozenset[str] = frozenset({"application/json", "application/x-ndjson", "application/yaml", "application/toml"})


def safe_name(name: str) -> str:
    """``name`` as a bare basename in NFC, or :class:`UnsafeNameError`."""
    if not name or name in {".", ".."} or "/" in name or "\\" in name or os.sep in name or (os.altsep and os.altsep in name):
        msg = f"unsafe file name: {name!r}"
        raise UnsafeNameError(msg, name)
    return unicodedata.normalize("NFC", Path(name).name)


def path_key(path: str | Path) -> str:
    """``path`` as one text key: absolute, symlinks and ``..`` resolved, so every spelling of a file is one key."""
    return str(Path(path).resolve())


def looks_binary(data: bytes) -> bool:
    """True when the first 8 KiB hold a NUL byte, the mark of a binary file."""
    return b"\x00" in data[:_SNIFF_BYTES]


def _fold(name: str) -> str:
    return unicodedata.normalize("NFC", name).casefold()


def name_collision(existing: list[str], name: str) -> str | None:
    """The existing name ``name`` equals only after folding case and normalization, if any.

    An exact match is not a collision (it is the same file). Two such names are one file on
    a case-insensitive file system and two in git.
    """
    if name in existing:
        return None
    folded = _fold(name)
    return next((present for present in existing if _fold(present) == folded), None)


@functools.cache
def _table() -> mimetypes.MimeTypes:
    """Python's built-in table plus :data:`REGISTERED_TYPES`; no host file is read into it."""
    table = mimetypes.MimeTypes(filenames=())
    for ext, media in REGISTERED_TYPES.items():
        table.add_type(media, ext, strict=True)
    return table


def media_type(name: str, declared: str | None = None) -> str:
    """``declared`` when given, else the type ``name``'s extension names, else ``application/octet-stream``.

    A compression suffix is an encoding, not the type: ``genome.vcf.gz`` is ``text/x-vcard``.
    """
    if declared:
        return declared
    guessed, _encoding = _table().guess_type(name.lower(), strict=True)
    return guessed or OCTET_STREAM


def is_text_media(media: str | None) -> bool:
    """Whether bytes of ``media`` decode as text: every ``text/*``, and :data:`TEXT_MEDIA_TYPES`."""
    return media is not None and (media.startswith("text/") or media in TEXT_MEDIA_TYPES)


__all__ = [
    "DEFAULT_SLUG_LENGTH",
    "MAX_PATH_BYTES",
    "OCTET_STREAM",
    "REGISTERED_TYPES",
    "SECRET_NAME_PATTERNS",
    "TEXT_MEDIA_TYPES",
    "AnyFileError",
    "Head",
    "PathEscapeError",
    "RepoPathCause",
    "Tail",
    "UnsafeEmptyError",
    "UnsafeNameError",
    "UnsafeRepoPathError",
    "dot_git",
    "empty_dir",
    "ensure_private_dir",
    "is_text_media",
    "looks_binary",
    "media_type",
    "name_collision",
    "path_key",
    "read_head",
    "read_tail",
    "repo_path",
    "resolve_within",
    "safe_name",
    "secret_pattern",
    "slugify",
    "unsafe_path",
]
