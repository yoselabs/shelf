from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Self

from jsonl_log._append import append_line, open_append

TRUNCATED = b"[truncated]\n"

PRIVATE = 0o600


def truncate_utf8(text: str, cap: int, marker: bytes = TRUNCATED) -> str:
    data = text.encode("utf-8")
    if len(data) <= cap:
        return text
    end = cap
    while end and data[end] & 0b1100_0000 == 0b1000_0000:
        end -= 1
    return data[:end].decode("utf-8") + "\n" + marker.decode("utf-8")


class CappedAppender:
    def __init__(self, fd: int, left: int, marker: bytes, *, line_cut: bool, closed: bool, at_line: bool) -> None:
        self._fd = fd
        self._left = left
        self._marker = marker
        self._line_cut = line_cut
        self._cut = closed
        self._at_line = at_line

    @classmethod
    def lines(cls, path: Path | str, cap: int, *, marker: bytes = TRUNCATED, mode: int = PRIVATE) -> Self:
        return cls._open(path, cap, marker, mode, line_cut=True)

    @classmethod
    def raw(cls, path: Path | str, cap: int, *, marker: bytes = TRUNCATED, mode: int = PRIVATE) -> Self:
        return cls._open(path, cap, marker, mode, line_cut=False)

    @classmethod
    def _open(cls, path: Path | str, cap: int, marker: bytes, mode: int, *, line_cut: bool) -> Self:
        if cap < 0:
            msg = f"cap must not be negative, got {cap}"
            raise ValueError(msg)
        fd = open_append(path, mode=mode)
        try:
            size = os.fstat(fd).st_size
            with Path(path).open("rb") as reader:
                _ = reader.seek(max(0, size - len(marker)))
                last = reader.read()
            closed = last == marker
            left = max(0, cap - size)
            at_line = not size or last.endswith(b"\n")
            if not at_line and not closed and left:
                _ = append_line(fd, b"\n")
                left, at_line = left - 1, True
        except OSError:
            os.close(fd)
            raise
        return cls(fd, left, marker, line_cut=line_cut, closed=closed, at_line=at_line)

    @property
    def truncated(self) -> bool:
        return self._cut

    def write(self, data: bytes) -> bool:
        if self._cut:
            return False
        whole = len(data) <= self._left
        kept = data if whole else data[: self._left]
        if not whole and self._line_cut:
            kept = kept[: kept.rfind(b"\n") + 1]
        out = kept
        if not whole:
            on_line = kept.endswith(b"\n") if kept else self._at_line
            out = kept + (b"" if on_line else b"\n") + self._marker
        self._cut = not whole
        try:
            _ = append_line(self._fd, out)
        except OSError:
            self._cut = True
            raise
        self._left -= len(kept)
        if kept:
            self._at_line = kept.endswith(b"\n")
        return whole

    def write_json(self, value: object) -> bool:
        return self.write(json.dumps(value, separators=(",", ":"), ensure_ascii=False).encode() + b"\n")

    def close(self) -> None:
        if self._fd >= 0:
            os.close(self._fd)
            self._fd = -1

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()
