from __future__ import annotations

from typing import TYPE_CHECKING

from atomic_io import atomic_write_bytes
from process_lock import ProcessLock

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

__all__ = ["Mailbox"]


class Mailbox:
    def __init__(self, path: Path, lock: Path | None = None, *, timeout: float | None = 30.0) -> None:
        self.path = path
        self.lock = lock if lock is not None else path.with_name(path.name + ".lock")
        self.timeout = timeout

    def post(self, update: Callable[[bytes | None], bytes | None]) -> bool:
        with self._locked():
            new = update(self._read())
            if new is None:
                return False
            atomic_write_bytes(self.path, new, fsync=False)
            return True

    def take(self) -> bytes | None:
        if not self.path.exists():
            return None
        with self._locked():
            got = self._read()
            self.path.unlink(missing_ok=True)
            return got

    def peek(self) -> bytes | None:
        return self._read()

    def _locked(self) -> ProcessLock:
        self.lock.parent.mkdir(parents=True, exist_ok=True)
        return ProcessLock.acquire_exclusive(self.lock, timeout=self.timeout, label="any-mailbox")

    def _read(self) -> bytes | None:
        try:
            return self.path.read_bytes()
        except FileNotFoundError:
            return None
