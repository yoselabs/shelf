from __future__ import annotations

import codecs
import errno
import os
import stat
from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pathlib import Path


@dataclass(frozen=True, slots=True)
class Head:
    text: str
    more: bool


@dataclass(frozen=True, slots=True)
class Tail:
    text: str
    cut: bool


def _open_regular(path: str | Path) -> int:
    descriptor = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_CLOEXEC)
    if stat.S_ISREG(os.fstat(descriptor).st_mode):
        return descriptor
    os.close(descriptor)
    raise OSError(errno.ENXIO, "not a regular file", str(path))


def read_head(path: str | Path, cap: int) -> Head:
    with os.fdopen(_open_regular(path), "rb") as stream:
        data = stream.read(cap + 1)
    more = len(data) > cap
    decoder = codecs.getincrementaldecoder("utf-8")(errors="replace")  # lossy-ok: display
    return Head(decoder.decode(data[:cap], final=not more), more)


def read_tail(path: str | Path, cap: int, *, lines: int | None = None) -> Tail:
    with os.fdopen(_open_regular(path), "rb") as stream:
        size = stream.seek(0, os.SEEK_END)
        start = max(0, size - cap)
        stream.seek(max(0, start - 1))
        data = stream.read(size - max(0, start - 1))
    cut = start > 0
    if cut:
        previous, data = data[:1], data[1:]
        if previous != b"\n":
            _partial, newline, data = data.partition(b"\n")
            data = data if newline else b""
    rows = data.decode("utf-8", "replace").splitlines(keepends=True)  # lossy-ok: display
    if lines is not None and len(rows) > lines:
        rows, cut = rows[len(rows) - lines :] if lines > 0 else rows[:0], True
    return Tail("".join(rows), cut)
