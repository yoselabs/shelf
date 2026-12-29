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
    pass


def engine_digest(files: Iterable[tuple[str, str | None]], *, length: int = 64) -> str:
    if not 1 <= length <= 64:
        message = f"length must be 1..64, got {length}"
        raise ValueError(message)
    kept = sorted({each for each in files if ".dist-info/" not in each[0] and not each[0].startswith("..")})
    for path, file_hash in kept:
        if file_hash is None:
            raise UnhashedFileError(path)
    text = "\n".join(f"{path} {file_hash}" for path, file_hash in kept)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:length]


def installed_files() -> Iterator[tuple[str, str | None]]:
    for distribution in metadata.distributions():
        record = distribution.read_text("RECORD")
        if record is None:
            message = f"{distribution.metadata['Name']}: no RECORD"
            raise UnhashedFileError(message)
        for path, file_hash, _size in csv.reader(record.splitlines()):
            yield path, file_hash or None


@cache
def installed_digest() -> str:
    return engine_digest(installed_files())
