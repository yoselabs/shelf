from __future__ import annotations

import asyncio
import re
from typing import TYPE_CHECKING

from atomic_io import atomic_write_text
from content_digest import digest_bytes

if TYPE_CHECKING:
    from pathlib import Path

__all__ = ["FileStore"]

_UNSAFE = re.compile(r"[^A-Za-z0-9_-]+")
_PREFIX_MAX = 32


class FileStore:
    def __init__(self, directory: Path) -> None:
        self.directory = directory

    def path_for(self, key: str) -> Path:
        prefix = _UNSAFE.sub("_", key)[:_PREFIX_MAX].strip("_")
        digest = digest_bytes(key.encode("utf-8", "surrogatepass"), length=64)
        return self.directory / (f"{prefix}-{digest}.txt" if prefix else f"{digest}.txt")

    async def get(self, key: str) -> str | None:
        return await asyncio.to_thread(self._read, self.path_for(key))

    async def put(self, key: str, value: str) -> None:
        await asyncio.to_thread(atomic_write_text, self.path_for(key), value)

    @staticmethod
    def _read(path: Path) -> str | None:
        try:
            return path.read_bytes().decode("utf-8")
        except FileNotFoundError:
            return None
