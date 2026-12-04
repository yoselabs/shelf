"""Follow a growing JSON-lines file by a cursor that knows which file it belongs to.

A :class:`Cursor` is ``(dev, inode, offset)``: the file's identity and the byte after the last whole line read. :func:`follow`
reads what came after it, at most ``max_bytes`` a call (the next page continues). A cursor that is not this file's (it was
replaced) or is past its end (it was truncated) answers ``replaced`` with the fresh tail instead of repeating or skipping lines.
A truncation that regrows past the old offset keeps its inode and size and is not detectable here. A file that is not there is
``available=False`` and the cursor stays; :data:`START` follows from the first byte of whatever file appears first.
A torn last line waits, an undecodable whole line is skipped, and a line longer than ``max_bytes`` is skipped so the cursor moves.

:func:`snapshot` reads a file from the start up to a byte bound; :func:`last_matching` scans newest first, bounded.
All of them read through one open descriptor, so the identity in the cursor is that of the bytes read.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import TYPE_CHECKING, Generic, TypeVar

from jsonl_log._errors import JsonlLogError
from jsonl_log.cursor import Entry, read_window, tail_of

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

_T = TypeVar("_T")

#: How many entries a ``replaced`` answer carries by default.
TAIL_ENTRIES = 20


@dataclass(frozen=True)
class Cursor:
    """A place in one file: its device, inode and the byte offset to read from. Text form ``dev:inode:offset``."""

    dev: int
    inode: int
    offset: int

    def __post_init__(self) -> None:
        if min(self.dev, self.inode, self.offset) < 0:
            msg = f"a cursor holds no negative number: {self}"
            raise ValueError(msg)

    def __str__(self) -> str:
        return f"{self.dev}:{self.inode}:{self.offset}"

    @classmethod
    def parse(cls, text: str) -> Cursor:
        """The cursor of its text form; ``ValueError`` for anything else (a client-held cursor is untrusted)."""
        parts = text.split(":")
        if len(parts) != 3 or not all(part.isascii() and part.isdecimal() for part in parts):
            msg = f"not a cursor: {text!r}"
            raise ValueError(msg)
        return cls(*(int(part) for part in parts))


#: The cursor of a file that is not there yet: it adopts the first file that appears, from its first byte.
START = Cursor(0, 0, 0)


@dataclass(frozen=True)
class Page(Generic[_T]):
    """One read: ``entries`` oldest first and the ``cursor`` to hand back."""

    entries: tuple[Entry[_T], ...]
    cursor: Cursor
    replaced: bool = False  # the cursor was not this file's: ``entries`` are its fresh tail
    available: bool = True  # False: no file (the cursor is unchanged)


def follow(path: Path, cursor: Cursor, decode: Callable[[bytes], _T], *, max_bytes: int, tail_n: int = TAIL_ENTRIES) -> Page[_T]:
    """What was appended after ``cursor``, at most ``max_bytes`` of the file; ``replaced`` with the last ``tail_n`` entries otherwise."""
    try:
        with path.open("rb") as handle:
            status = os.fstat(handle.fileno())
            here = Cursor(status.st_dev, status.st_ino, 0)
            at = here if cursor == START else cursor
            if (at.dev, at.inode) != (here.dev, here.inode) or at.offset > status.st_size:
                entries, end = tail_of(handle, status.st_size, decode, tail_n, max_bytes)
                return Page(tuple(entries), Cursor(here.dev, here.inode, end), replaced=True)
            entries, end = read_window(handle, at.offset, decode, max_bytes)
            return Page(tuple(entries), Cursor(here.dev, here.inode, end))
    except OSError:
        return Page((), cursor, available=False)


def snapshot(path: Path, decode: Callable[[bytes], _T], *, max_bytes: int) -> Page[_T]:
    """The whole lines in the first ``max_bytes`` of the file, with a cursor after them to follow from."""
    try:
        with path.open("rb") as handle:
            status = os.fstat(handle.fileno())
            entries, end = read_window(handle, 0, decode, min(status.st_size, max_bytes) or 1)
            return Page(tuple(entries), Cursor(status.st_dev, status.st_ino, end))
    except OSError:
        return Page((), START, available=False)


class ScanLimitError(JsonlLogError):
    """:func:`last_matching` read ``max_bytes`` from the end without a match and without reaching the start of the file."""

    def __init__(self, path: Path, max_bytes: int) -> None:
        self.path = path
        self.max_bytes = max_bytes
        super().__init__(f"no match in the last {max_bytes} bytes of {path}, and the file is longer")


def last_matching(path: Path, decode: Callable[[bytes], _T], matches: Callable[[_T], bool], *, max_bytes: int) -> Entry[_T] | None:
    """The newest complete entry whose data ``matches``; ``None`` when the whole file holds none or it is missing.

    Reads at most ``max_bytes`` from the end; a longer search raises :class:`ScanLimitError` (unknown is not none).
    """
    try:
        with path.open("rb") as handle:
            end = os.fstat(handle.fileno()).st_size
            entries, _ = tail_of(handle, end, decode, end + 1, max_bytes)
    except FileNotFoundError:
        return None
    for entry in reversed(entries):
        if matches(entry.data):
            return entry
    if end > max_bytes:
        raise ScanLimitError(path, max_bytes)
    return None
