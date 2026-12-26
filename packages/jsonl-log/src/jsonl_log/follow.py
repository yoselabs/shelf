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

TAIL_ENTRIES = 20


@dataclass(frozen=True)
class Cursor:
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
        parts = text.split(":")
        if len(parts) != 3 or not all(part.isascii() and part.isdecimal() for part in parts):
            msg = f"not a cursor: {text!r}"
            raise ValueError(msg)
        return cls(*(int(part) for part in parts))


START = Cursor(0, 0, 0)


@dataclass(frozen=True)
class Page(Generic[_T]):
    entries: tuple[Entry[_T], ...]
    cursor: Cursor
    replaced: bool = False
    available: bool = True


def follow(path: Path, cursor: Cursor, decode: Callable[[bytes], _T], *, max_bytes: int, tail_n: int = TAIL_ENTRIES) -> Page[_T]:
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
    try:
        with path.open("rb") as handle:
            status = os.fstat(handle.fileno())
            entries, end = read_window(handle, 0, decode, min(status.st_size, max_bytes) or 1)
            return Page(tuple(entries), Cursor(status.st_dev, status.st_ino, end))
    except OSError:
        return Page((), START, available=False)


class ScanLimitError(JsonlLogError):
    def __init__(self, path: Path, max_bytes: int) -> None:
        self.path = path
        self.max_bytes = max_bytes
        super().__init__(f"no match in the last {max_bytes} bytes of {path}, and the file is longer")


def last_matching(path: Path, decode: Callable[[bytes], _T], matches: Callable[[_T], bool], *, max_bytes: int) -> Entry[_T] | None:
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
