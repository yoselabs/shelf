from __future__ import annotations

import fcntl
import json
from contextlib import contextmanager
from typing import TYPE_CHECKING

from atomic_io import atomic_write_json
from content_digest import digest

if TYPE_CHECKING:
    from collections.abc import Generator
    from pathlib import Path

VERSION = 1
KEY_LENGTH = 32


def key(**parts: object) -> str:
    return digest(parts, length=KEY_LENGTH)


class Receipts:
    def __init__(self, path: Path, *, keep: int = 50) -> None:
        self._path = path
        self._keep = keep

    def has(self, name: str, key: str) -> bool:
        return key in self._read().get(name, [])

    def remembers(self, name: str) -> bool:
        return bool(self._read().get(name))

    def record(self, name: str, key: str) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        with self._locked():
            receipts = self._read()
            receipts[name] = [key, *(k for k in receipts.get(name, []) if k != key)][: self._keep]
            atomic_write_json(self._path, {"version": VERSION, "receipts": receipts}, indent=1, sort_keys=True)

    @contextmanager
    def _locked(self) -> Generator[None]:
        with self._path.with_name(self._path.name + ".lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            yield

    def _read(self) -> dict[str, list[str]]:
        try:
            data = json.loads(self._path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        receipts = data.get("receipts") if isinstance(data, dict) else None
        if not isinstance(receipts, dict):
            return {}
        return {
            name: [k for k in keys if isinstance(k, str)]
            for name, keys in receipts.items()
            if isinstance(name, str) and isinstance(keys, list)
        }
