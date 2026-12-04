"""The identity of an installed environment: one digest of every installed file, so two results compare only when the same code made them.

The digest is sha256 over the sorted ``(path, hash)`` pairs of every installed distribution's ``RECORD``, leaving out each
``*.dist-info/`` entry (install-time files such as ``direct_url.json`` and the ``RECORD`` itself) and every path outside the
environment (those start with ``..``: console scripts). A file with no recorded hash fails: the digest is never partial.
Each line hashed is ``"<path> <hash>"``, lines joined by ``\\n``, UTF-8.
"""

from __future__ import annotations

import csv
import hashlib
from functools import cache
from importlib import metadata
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Iterable, Iterator

__all__ = ["UnhashedFileError", "engine_digest", "installed_digest", "installed_files"]


class UnhashedFileError(Exception):
    """An installed file has no hash in its distribution's ``RECORD``, so the digest could not witness it."""


def engine_digest(files: Iterable[tuple[str, str | None]], *, length: int = 64) -> str:
    """The digest of ``(path, hash)`` pairs (full 64 hex by default); a ``None`` hash raises :class:`UnhashedFileError`."""
    if not 1 <= length <= 64:
        message = f"length must be 1..64, got {length}"
        raise ValueError(message)
    kept = sorted({each for each in files if ".dist-info/" not in each[0] and not each[0].startswith("..")})  # a repeat counts once
    for path, file_hash in kept:
        if file_hash is None:
            raise UnhashedFileError(path)
    text = "\n".join(f"{path} {file_hash}" for path, file_hash in kept)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:length]


def installed_files() -> Iterator[tuple[str, str | None]]:
    """Every file of every installed distribution with its recorded hash (``sha256=...``), read from its ``RECORD``."""
    for distribution in metadata.distributions():
        record = distribution.read_text("RECORD")
        if record is None:
            message = f"{distribution.metadata['Name']}: no RECORD"
            raise UnhashedFileError(message)
        for path, file_hash, _size in csv.reader(record.splitlines()):
            yield path, file_hash or None


@cache
def installed_digest() -> str:
    """The digest of this interpreter's environment, read once per process."""
    return engine_digest(installed_files())
