"""An append-only file with a total byte budget: past it, one marker line and nothing more. Evidence, never rotated away.

The budget is ``cap`` minus the bytes already in the file, so a resumed writer shares one cap with the run before it. The cap is
cut at a line (default: a line that does not fit is not started) or at the byte. The marker is written once; a file that already ends
in it, or a write the system refuses with ``OnError.DROP``, closes the budget for good. A file whose last line is torn (a writer
that died mid-line) is closed with a newline before the first append, so no line is glued to it.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Self

from jsonl_log._append import append_line, open_append

#: The line written once when the budget runs out.
TRUNCATED = b"[truncated]\n"

#: The default mode of a new file: its owner only (it can hold command output).
PRIVATE = 0o600


def truncate_utf8(text: str, cap: int, marker: bytes = TRUNCATED) -> str:
    """``text`` as is when it fits ``cap`` bytes; else its first ``cap`` bytes (never half a character), a newline and ``marker``."""
    data = text.encode("utf-8")
    if len(data) <= cap:
        return text
    end = cap
    while end and data[end] & 0b1100_0000 == 0b1000_0000:  # a continuation byte: the cut is inside a character
        end -= 1
    return data[:end].decode("utf-8") + "\n" + marker.decode("utf-8")


class CappedAppender:
    """One capped file. ``write`` returns whether the whole of ``data`` is in the file; an ``OSError`` of the system propagates."""

    def __init__(self, fd: int, left: int, marker: bytes, *, line_cut: bool, closed: bool, at_line: bool) -> None:
        self._fd = fd
        self._left = left
        self._marker = marker
        self._line_cut = line_cut
        self._cut = closed
        self._at_line = at_line  # the file ends with a newline (or is empty)

    @classmethod
    def lines(cls, path: Path | str, cap: int, *, marker: bytes = TRUNCATED, mode: int = PRIVATE) -> Self:
        """Open (creating) ``path`` for appending lines, at most ``cap`` bytes in all before the marker.

        A write that does not fit writes only its complete lines that do, so a JSON record is never cut in two.
        """
        return cls._open(path, cap, marker, mode, line_cut=True)

    @classmethod
    def raw(cls, path: Path | str, cap: int, *, marker: bytes = TRUNCATED, mode: int = PRIVATE) -> Self:
        """:meth:`lines` for raw output: a write that does not fit is cut at the byte (a character may be split)."""
        return cls._open(path, cap, marker, mode, line_cut=False)

    @classmethod
    def _open(cls, path: Path | str, cap: int, marker: bytes, mode: int, *, line_cut: bool) -> Self:
        if cap < 0:
            msg = f"cap must not be negative, got {cap}"
            raise ValueError(msg)
        fd = open_append(path, mode=mode)
        try:
            size = os.fstat(fd).st_size
            with Path(path).open("rb") as reader:  # the append descriptor cannot read
                _ = reader.seek(max(0, size - len(marker)))
                last = reader.read()
            closed = last == marker
            left = max(0, cap - size)
            at_line = not size or last.endswith(b"\n")
            if not at_line and not closed and left:
                _ = append_line(fd, b"\n")  # a torn last line: end it, never glue the next one to it
                left, at_line = left - 1, True
        except OSError:
            os.close(fd)
            raise
        return cls(fd, left, marker, line_cut=line_cut, closed=closed, at_line=at_line)

    @property
    def truncated(self) -> bool:
        """The budget is spent (or a write was dropped): nothing more is written."""
        return self._cut

    def write(self, data: bytes) -> bool:
        """Append ``data``; ``False`` when any of it was left out (the budget ended, or a write was dropped)."""
        if self._cut:
            return False
        whole = len(data) <= self._left
        kept = data if whole else data[: self._left]
        if not whole and self._line_cut:
            kept = kept[: kept.rfind(b"\n") + 1]  # only the complete lines that fit
        out = kept
        if not whole:
            on_line = kept.endswith(b"\n") if kept else self._at_line
            out = kept + (b"" if on_line else b"\n") + self._marker
        self._cut = not whole
        try:
            _ = append_line(self._fd, out)
        except OSError:
            self._cut = True  # a refused write ends the budget; the caller decides whether that is fatal
            raise
        self._left -= len(kept)
        if kept:
            self._at_line = kept.endswith(b"\n")
        return whole

    def write_json(self, value: object) -> bool:
        """:meth:`write` of ``value`` as one compact JSON line."""
        return self.write(json.dumps(value, separators=(",", ":"), ensure_ascii=False).encode() + b"\n")

    def close(self) -> None:
        if self._fd >= 0:
            os.close(self._fd)
            self._fd = -1

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()
