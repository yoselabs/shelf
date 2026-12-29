from __future__ import annotations

import contextlib
import os
from typing import TYPE_CHECKING, BinaryIO

from atomic_io import atomic_replace_bytes

from jsonl_log._append import append_line, open_append

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path


def _filter(raw: bytes, keep: Callable[[bytes], bool]) -> tuple[int, bytes]:
    dropped = 0
    out: list[bytes] = []
    for line in raw.split(b"\n"):
        if not line.strip():
            continue
        if keep(line):
            out.append(line + b"\n")
        else:
            dropped += 1
    return dropped, b"".join(out)


class _Puller:
    def __init__(self, f: BinaryIO) -> None:
        self._f = f
        self.offset = 0

    def pull(self, keep: Callable[[bytes], bool]) -> tuple[int, bytes, bytes]:
        _ = self._f.seek(self.offset)
        raw = self._f.read()
        cut = raw.rfind(b"\n") + 1
        self.offset += cut
        dropped, kept = _filter(raw[:cut], keep)
        return dropped, kept, raw[cut:]


def _sync_dir(path: Path) -> None:
    with contextlib.suppress(OSError):
        fd = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)


def rewrite_file(path: Path, keep: Callable[[bytes], bool], *, then: Callable[[], None]) -> int:
    try:
        old = path.open("rb")
    except FileNotFoundError:
        return 0
    with old:
        puller = _Puller(old)
        dropped, kept, torn = puller.pull(keep)
        if not dropped:
            return 0
        more, tail, torn = puller.pull(keep)
        dropped += more
        body = kept + tail + (torn + b"\n" if torn.strip() else b"")
        atomic_replace_bytes(path, body, fsync=True)
        _sync_dir(path)
        then()
        puller.offset += len(torn)
        more, late, torn = puller.pull(keep)
        dropped += more
        if late:
            fd = open_append(path)
            try:
                _ = append_line(fd, late)
            finally:
                os.close(fd)
    return dropped
