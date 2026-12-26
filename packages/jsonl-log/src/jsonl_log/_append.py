from __future__ import annotations

import os

FILE_MODE = 0o666


def open_append(path: str | os.PathLike[str], *, mode: int = FILE_MODE) -> int:
    return os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, mode)


def append_line(fd: int, data: bytes) -> int:
    view = memoryview(data)
    while view:
        view = view[os.write(fd, view) :]
    return os.lseek(fd, 0, os.SEEK_CUR) - len(data)
