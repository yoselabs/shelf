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

TEXT_MEDIA_TYPES: frozenset[str] = frozenset({"application/json", "application/x-ndjson", "application/yaml", "application/toml"})


def safe_name(name: str) -> str:
    if not name or name in {".", ".."} or "/" in name or "\\" in name or os.sep in name or (os.altsep and os.altsep in name):
        msg = f"unsafe file name: {name!r}"
        raise UnsafeNameError(msg, name)
    return unicodedata.normalize("NFC", Path(name).name)


def path_key(path: str | Path) -> str:
    return str(Path(path).resolve())


def looks_binary(data: bytes) -> bool:
    return b"\x00" in data[:_SNIFF_BYTES]


def _fold(name: str) -> str:
    return unicodedata.normalize("NFC", name).casefold()


def name_collision(existing: list[str], name: str) -> str | None:
    if name in existing:
        return None
    folded = _fold(name)
    return next((present for present in existing if _fold(present) == folded), None)


@functools.cache
def _table() -> mimetypes.MimeTypes:
    table = mimetypes.MimeTypes(filenames=())
    for ext, media in REGISTERED_TYPES.items():
        table.add_type(media, ext, strict=True)
    return table


def media_type(name: str, declared: str | None = None) -> str:
    if declared:
        return declared
    guessed, _encoding = _table().guess_type(name.lower(), strict=True)
    return guessed or OCTET_STREAM


def is_text_media(media: str | None) -> bool:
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
