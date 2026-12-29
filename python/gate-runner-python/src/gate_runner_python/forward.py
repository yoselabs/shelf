from __future__ import annotations

import codecs
import re
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Callable

_PROGRESS = re.compile(r"[sxXFE]*\.[.sxXFE]*")


class Forward:
    def __init__(self, write: Callable[[str], None]) -> None:
        self._write = write
        self._decoder = codecs.getincrementaldecoder("utf-8")("replace")
        self._line = ""
        self._sent = 0

    def feed(self, chunk: bytes) -> None:
        *lines, rest = (self._line + self._decoder.decode(chunk)).split("\n")
        for line in lines:
            self._write(line[self._sent :] + "\n")
            self._sent = 0
        self._line = rest
        if len(rest) > self._sent and _PROGRESS.fullmatch(rest):
            self._write(rest[self._sent :])
            self._sent = len(rest)

    def close(self) -> None:
        tail = self._line + self._decoder.decode(b"", final=True)
        if tail[self._sent :]:
            self._write(tail[self._sent :])
        self._line, self._sent = "", 0
