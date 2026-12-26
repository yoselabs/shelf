from __future__ import annotations

import contextlib
import json
import os
import threading
from pathlib import Path
from typing import TYPE_CHECKING, Self, TypeVar

from jsonl_log._append import append_line, open_append
from jsonl_log._errors import JsonlLogError
from jsonl_log._retention import expire
from jsonl_log._rewrite import rewrite_file
from jsonl_log.capped import PRIVATE, TRUNCATED, CappedAppender, truncate_utf8
from jsonl_log.cursor import Entry, Jsonl, decode_object, read_from, tail
from jsonl_log.follow import START, TAIL_ENTRIES, Cursor, Page, ScanLimitError, follow, last_matching, snapshot

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator

_T = TypeVar("_T")

ROTATE_BYTES = 5 * 1024 * 1024

KEEP = 5

LOCK_TIMEOUT = 30.0

_REAPPEND = 3


class LogClosedError(JsonlLogError):
    def __init__(self, path: Path) -> None:
        self.path = path
        super().__init__(f"the log {path} is closed")


class LineLostError(JsonlLogError):
    def __init__(self, path: Path) -> None:
        self.path = path
        super().__init__(f"the line for {path} may be lost: the file was replaced under every append attempt")


class LineError(JsonlLogError):
    def __init__(self, path: Path) -> None:
        self.path = path
        super().__init__(f"a line for {path} holds a newline before its end")


def read_lines(path: Path) -> Iterator[bytes]:
    try:
        raw = path.read_bytes()
    except FileNotFoundError:
        return
    for line in raw.splitlines():
        if line.strip():
            yield line


def read(path: Path, decode: Callable[[bytes], _T]) -> Iterator[_T]:
    for line in read_lines(path):
        with contextlib.suppress(ValueError):
            yield decode(line)


def _rotated(path: Path, n: int) -> Path:
    return path.with_name(f"{path.name}.{n}")


class JsonlReader:
    def __init__(self, path: Path | str, *, keep: int = KEEP) -> None:
        if keep < 1:
            msg = f"keep must be at least 1, got {keep}"
            raise ValueError(msg)
        self._path = Path(path)
        self._keep = keep

    @property
    def path(self) -> Path:
        return self._path

    def files(self) -> list[Path]:
        return [self._path, *(_rotated(self._path, n) for n in range(1, self._keep))]

    def records(self, decode: Callable[[bytes], _T]) -> Iterator[_T]:
        for path in self.files():
            yield from read(path, decode)


class JsonlLog:
    def __init__(
        self,
        path: Path | str,
        *,
        rotate_bytes: int = ROTATE_BYTES,
        keep: int = KEEP,
        max_age: float | None = None,
        rotate_lock: bool | Path | str = False,
    ) -> None:
        if keep < 1:
            msg = f"keep must be at least 1, got {keep}"
            raise ValueError(msg)
        path = Path(path)
        self._path = path
        self._rotate_bytes = rotate_bytes
        self._keep = keep
        self._max_age = max_age
        self._fd: int | None = None
        self._closed = False
        self._transient = False
        self._mutex = threading.RLock()
        self._lock_path: Path | None = (
            path.with_name(path.name + ".lock") if rotate_lock is True else Path(rotate_lock) if rotate_lock else None
        )

    @classmethod
    def open(
        cls,
        path: Path | str,
        *,
        rotate_bytes: int = ROTATE_BYTES,
        keep: int = KEEP,
        max_age: float | None = None,
        rotate_lock: bool | Path | str = False,
    ) -> JsonlLog:
        log = cls(Path(path), rotate_bytes=rotate_bytes, keep=keep, max_age=max_age, rotate_lock=rotate_lock)
        _ = log._current_fd()
        _ = log.prune()
        return log

    @property
    def path(self) -> Path:
        return self._path

    @property
    def closed(self) -> bool:
        return self._closed

    def close(self) -> None:
        self._close_file()
        self._closed = True

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def append(self, line: bytes) -> None:
        _ = self.append_at(line)

    def append_at(self, line: bytes) -> int:
        if self._closed:
            raise LogClosedError(self._path)
        data = line if line.endswith(b"\n") else line + b"\n"
        if b"\n" in data[:-1]:
            raise LineError(self._path)
        with self._mutex:
            try:
                fd = self._current_fd()
                size = os.fstat(fd).st_size
                if size and size + len(data) > self._rotate_bytes:
                    self._rotate(len(data))
                    fd = self._current_fd()
                at = append_line(fd, data)
                for attempt in range(_REAPPEND + 1):
                    if os.fstat(fd).st_nlink:
                        return at
                    if attempt == _REAPPEND:
                        break
                    self._close_file()
                    fd = self._current_fd()
                    at = append_line(fd, data)
                raise LineLostError(self._path)
            finally:
                if self._transient:
                    self._close_file()

    def append_json(self, value: object) -> None:
        self.append(json.dumps(value, separators=(",", ":"), ensure_ascii=False).encode())

    def files(self) -> list[Path]:
        return JsonlReader(self._path, keep=self._keep).files()

    def records(self, decode: Callable[[bytes], _T]) -> Iterator[_T]:
        return JsonlReader(self._path, keep=self._keep).records(decode)

    def prune(self, *, now: float | None = None) -> list[Path]:
        if self._max_age is None:
            return []
        return expire((_rotated(self._path, n) for n in range(1, self._keep)), self._max_age, now=now)

    def _current_fd(self) -> int:
        if self._fd is not None:
            try:
                if self._path.stat().st_ino == os.fstat(self._fd).st_ino:
                    return self._fd
            except FileNotFoundError:
                pass
            self._close_file()
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._fd = open_append(self._path)
        return self._fd

    def _close_file(self) -> None:
        if self._fd is not None:
            os.close(self._fd)
            self._fd = None

    def locked(self, *, timeout: float | None = LOCK_TIMEOUT) -> contextlib.AbstractContextManager[object]:
        if self._lock_path is None:
            return contextlib.nullcontext()
        from process_lock import ProcessLock  # noqa: PLC0415

        return ProcessLock.acquire(self._lock_path, timeout=timeout, label="jsonl-log")

    def rewrite(self, keep: Callable[[bytes], bool]) -> int:
        if self._lock_path is None:
            msg = "rewrite needs rotate_lock"
            raise JsonlLogError(msg)
        if self._closed:
            raise LogClosedError(self._path)
        with self._mutex, self.locked():
            return rewrite_file(self._path, keep, then=self._close_file)

    def release_fd(self) -> None:
        with self._mutex:
            self._transient = True
            self._close_file()

    def _rotate(self, incoming: int = 0) -> None:
        with self.locked():
            self._close_file()
            if self._lock_path is not None:
                try:
                    size = self._path.stat().st_size
                except FileNotFoundError:
                    size = 0
                if not size or size + incoming <= self._rotate_bytes:
                    return
            self._shift()

    def _shift(self) -> None:
        if self._keep == 1:
            self._path.unlink(missing_ok=True)
        else:
            for n in range(self._keep - 1, 1, -1):
                with contextlib.suppress(FileNotFoundError):
                    _rotated(self._path, n - 1).replace(_rotated(self._path, n))
            with contextlib.suppress(FileNotFoundError):
                self._path.replace(_rotated(self._path, 1))
        _ = self.prune()


def held(path: Path | str, **options: object) -> JsonlLog:
    from jsonl_log._held import HELD  # noqa: PLC0415

    return HELD.get(path, options)


def close_held(path: Path | str | None = None) -> None:
    from jsonl_log._held import HELD  # noqa: PLC0415

    HELD.close(path)


def held_count(path: Path | str | None = None) -> int:
    from jsonl_log._held import HELD  # noqa: PLC0415

    return HELD.count(path)


__all__ = [
    "KEEP",
    "LOCK_TIMEOUT",
    "PRIVATE",
    "ROTATE_BYTES",
    "START",
    "TAIL_ENTRIES",
    "TRUNCATED",
    "CappedAppender",
    "Cursor",
    "Entry",
    "Jsonl",
    "JsonlLog",
    "JsonlLogError",
    "JsonlReader",
    "LineError",
    "LineLostError",
    "LogClosedError",
    "Page",
    "ScanLimitError",
    "append_line",
    "close_held",
    "decode_object",
    "expire",
    "follow",
    "held",
    "held_count",
    "last_matching",
    "open_append",
    "read",
    "read_from",
    "read_lines",
    "snapshot",
    "tail",
    "truncate_utf8",
]
