"""Bounded reads of a text file's first or last bytes: never creates, never opens a FIFO, raises ``OSError`` when unreadable."""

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
    """The first bytes of a file as text; :attr:`more` is True when the file goes on past the cap."""

    text: str
    more: bool


@dataclass(frozen=True, slots=True)
class Tail:
    """The last bytes (or lines) of a file as text; :attr:`cut` is True when earlier content was left out."""

    text: str
    cut: bool


def _open_regular(path: str | Path) -> int:
    """A read descriptor on a regular file; ``OSError`` for a missing path, a directory, or a FIFO or device (it could block)."""
    descriptor = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_CLOEXEC)
    if stat.S_ISREG(os.fstat(descriptor).st_mode):
        return descriptor
    os.close(descriptor)
    raise OSError(errno.ENXIO, "not a regular file", str(path))


def read_head(path: str | Path, cap: int) -> Head:
    """The first ``cap`` bytes of ``path`` decoded as UTF-8 (``replace``).

    Raises ``OSError`` when ``path`` is not a readable regular file (``FileNotFoundError`` for a missing one).
    A multi-byte character cut by the cap is dropped rather than shown as a replacement mark.
    """
    with os.fdopen(_open_regular(path), "rb") as stream:
        data = stream.read(cap + 1)
    more = len(data) > cap
    decoder = codecs.getincrementaldecoder("utf-8")(errors="replace")  # lossy-ok: display: a log's first bytes
    return Head(decoder.decode(data[:cap], final=not more), more)


def read_tail(path: str | Path, cap: int, *, lines: int | None = None) -> Tail:
    """The last ``cap`` bytes of ``path`` decoded as UTF-8 (``replace``).

    Raises ``OSError`` when ``path`` is not a readable regular file (``FileNotFoundError`` for a missing one).
    When the file is longer than ``cap`` the first line is usually cut, so it is dropped: the text starts at a line
    boundary and :attr:`Tail.cut` is True. (One line longer than ``cap`` therefore comes back empty and cut.)
    ``lines`` keeps only that many last lines; a line left out also sets ``cut``.
    """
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
    rows = data.decode("utf-8", "replace").splitlines(keepends=True)  # lossy-ok: display: a log's last bytes
    if lines is not None and len(rows) > lines:
        rows, cut = rows[len(rows) - lines :] if lines > 0 else rows[:0], True
    return Tail("".join(rows), cut)
