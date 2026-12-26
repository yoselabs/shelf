from __future__ import annotations

import contextlib
import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, BinaryIO, Generic, TypeVar

from jsonl_log._append import append_line, open_append

if TYPE_CHECKING:
    from collections.abc import Callable

_T = TypeVar("_T")

CHUNK = 1 << 16


@dataclass(frozen=True)
class Entry(Generic[_T]):
    start: int
    end: int
    data: _T


def decode_object(line: bytes) -> dict[str, object]:
    data = json.loads(line.decode("utf-8"))
    if not isinstance(data, dict):
        msg = "a JSON line that is not an object"
        raise ValueError(msg)  # noqa: TRY004
    return data


def size(path: Path) -> int:
    try:
        return path.stat().st_size
    except OSError:
        return 0


def read_from(
    path: Path, decode: Callable[[bytes], _T], offset: int = 0, limit: int | None = None, *, max_bytes: int | None = None
) -> tuple[list[Entry[_T]], int]:
    try:
        with path.open("rb") as handle:
            if offset > os.fstat(handle.fileno()).st_size:
                offset = 0
            _ = handle.seek(offset)
            if max_bytes is not None:
                return read_window(handle, offset, decode, max_bytes, limit)
            if limit is None:
                return _parse(handle.read(), offset, None, decode)
            buffer = b""
            while True:
                chunk = handle.read(CHUNK)
                buffer += chunk
                entries, cursor = _parse(buffer, offset, limit, decode)
                if not chunk or len(entries) >= limit:
                    return entries, cursor
    except OSError:
        return [], offset


def read_window(
    handle: BinaryIO, offset: int, decode: Callable[[bytes], _T], max_bytes: int, limit: int | None = None
) -> tuple[list[Entry[_T]], int]:
    _ = handle.seek(offset)
    chunk = handle.read(max_bytes)
    entries, cursor = _parse(chunk, offset, limit, decode)
    if cursor == offset and len(chunk) >= max_bytes and limit != 0:
        cursor += len(chunk)
    return entries, cursor


def tail(path: Path, decode: Callable[[bytes], _T], n: int, before: int | None = None, *, max_bytes: int | None = None) -> list[Entry[_T]]:
    end = size(path) if before is None else min(before, size(path))
    if n <= 0 or end == 0:
        return []
    with path.open("rb") as handle:
        return tail_of(handle, end, decode, n, max_bytes)[0]


def tail_of(handle: BinaryIO, end: int, decode: Callable[[bytes], _T], n: int, max_bytes: int | None) -> tuple[list[Entry[_T]], int]:
    floor = 0 if max_bytes is None else max(0, end - max_bytes)
    low, raw = end, b""
    while low > floor and raw.count(b"\n") <= n:
        low = max(floor, low - CHUNK)
        _ = handle.seek(low)
        raw = handle.read(end - low)
    if low > 0:
        cut = raw.find(b"\n")
        low, raw = low + cut + 1, raw[cut + 1 :]
    entries, cursor = _parse(raw, low, None, decode)
    return (entries[-n:] if n > 0 else []), cursor


class Jsonl:
    def __init__(self, path: Path | str) -> None:
        self.path = Path(path)

    def append(self, data: dict[str, object]) -> int:
        line = (json.dumps(data, ensure_ascii=False) + "\n").encode("utf-8")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd = open_append(self.path)
        try:
            return append_line(fd, line)
        finally:
            os.close(fd)

    def size(self) -> int:
        return size(self.path)

    def read_from(self, offset: int = 0, limit: int | None = None) -> tuple[list[Entry[dict[str, object]]], int]:
        return read_from(self.path, decode_object, offset, limit)

    def tail(self, n: int, before: int | None = None) -> list[Entry[dict[str, object]]]:
        return tail(self.path, decode_object, n, before)


def _parse(raw: bytes, base: int, limit: int | None, decode: Callable[[bytes], _T]) -> tuple[list[Entry[_T]], int]:
    entries: list[Entry[_T]] = []
    pos = 0
    while limit is None or len(entries) < limit:
        newline = raw.find(b"\n", pos)
        if newline < 0:
            break
        with contextlib.suppress(ValueError):
            entries.append(Entry(base + pos, base + newline + 1, decode(raw[pos:newline])))
        pos = newline + 1
    return entries, base + pos
