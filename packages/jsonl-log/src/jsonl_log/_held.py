from __future__ import annotations

import os
import threading
from typing import TYPE_CHECKING, Generic, Protocol, TypeVar

from any_file import path_key

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

MAX_OPEN = 16
L = TypeVar("L", bound="Holdable")


class Holdable(Protocol):
    @property
    def closed(self) -> bool: ...
    def close(self) -> None: ...
    def release_fd(self) -> None: ...


class HeldLogs(Generic[L]):
    def __init__(self, opener: Callable[..., L]) -> None:
        self._opener = opener
        self._lock = threading.RLock()
        self._logs: dict[str, tuple[int, L, dict[str, object]]] = {}

    def get(self, path: Path | str, options: dict[str, object]) -> L:
        key, pid = path_key(path), os.getpid()
        with self._lock:
            entry = self._logs.pop(key, None)
            if entry is not None and (entry[0] != pid or entry[1].closed):
                entry[1].close()
                entry = None
            elif entry is not None and entry[2] != options:
                self._logs[key] = entry
                msg = f"{key} is held with options {entry[2]}, asked for {options}"
                raise ValueError(msg)
            if entry is None:
                for k in [k for k, v in self._logs.items() if v[0] != pid]:
                    self._close(k)
                while len(self._logs) >= MAX_OPEN:
                    self._evict(next(iter(self._logs)))
                entry = (pid, self._opener(key, **options), dict(options))
            self._logs[key] = entry
            return entry[1]

    def close(self, path: Path | str | None) -> None:
        with self._lock:
            for key in list(self._logs) if path is None else [path_key(path)]:
                self._close(key)

    def count(self, path: Path | str | None) -> int:
        with self._lock:
            pid = os.getpid()
            return sum(1 for k, v in self._logs.items() if v[0] == pid and (path is None or k == path_key(path)))

    def _close(self, key: str) -> None:
        entry = self._logs.pop(key, None)
        if entry is not None:
            entry[1].close()

    def _evict(self, key: str) -> None:
        entry = self._logs.pop(key, None)
        if entry is not None:
            entry[1].release_fd()
