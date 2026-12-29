from __future__ import annotations

import asyncio
import fcntl
import json
import os
import time
from dataclasses import dataclass
from typing import TYPE_CHECKING

from any_lease._keyfile import keyfile

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable
    from pathlib import Path


@dataclass(frozen=True)
class PaceStatus:
    next_slot: float
    blocked_until: float | None
    reason: str


class Pacer:
    def __init__(
        self,
        root: Path,
        *,
        clock: Callable[[], float] = time.time,
        sleep: Callable[[float], object] = time.sleep,
        asleep: Callable[[float], Awaitable[object]] = asyncio.sleep,
    ) -> None:
        self.root = root
        self._clock = clock
        self._sleep = sleep
        self._asleep = asleep

    def penalize(self, key: str, seconds: float, *, reason: str = "") -> float:
        if seconds < 0:
            msg = f"seconds must not be negative, got {seconds}"
            raise ValueError(msg)
        fd = self._open(key)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
            until, _ = self._read_block(key)
            wanted = self._clock() + seconds
            if until is not None and until >= wanted:
                return until
            self._write_block(key, wanted, reason)
            return wanted
        finally:
            os.close(fd)

    def blocked_until(self, key: str) -> float | None:
        return self.status(key).blocked_until

    def clear(self, key: str) -> None:
        fd = self._open(key)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
            self._write_block(key, 0.0, "")
        finally:
            os.close(fd)

    def status(self, key: str) -> PaceStatus:
        now = self._clock()
        try:
            fd = os.open(self.root / f"{keyfile(key)}.pace", os.O_RDONLY)
        except FileNotFoundError:
            return PaceStatus(next_slot=now, blocked_until=None, reason="")
        try:
            fcntl.flock(fd, fcntl.LOCK_SH)
            nxt = _read(fd)
            until, reason = self._read_block(key)
        finally:
            os.close(fd)
        if until is not None and until <= now:
            until, reason = None, ""
        return PaceStatus(next_slot=max(now, nxt, until or 0.0), blocked_until=until, reason=reason)

    def reserve(self, key: str, every: float) -> float:
        return self._reserve(key, every)[0]

    def wait(self, key: str, every: float) -> float:
        slot, delay = self._reserve(key, every)
        if delay > 0:
            self._sleep(delay)
        return slot

    async def apace(self, key: str, every: float) -> float:
        slot, delay = self._reserve(key, every)
        if delay > 0:
            await self._asleep(delay)
        return slot

    def _reserve(self, key: str, every: float) -> tuple[float, float]:
        if every < 0:
            msg = f"every must not be negative, got {every}"
            raise ValueError(msg)
        fd = self._open(key)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
            now = self._clock()
            until, _ = self._read_block(key)
            slot = max(now, _read(fd), until or 0.0)
            data = repr(slot + every).encode()
            os.pwrite(fd, data, 0)
            os.ftruncate(fd, len(data))
            return slot, slot - now
        finally:
            os.close(fd)

    def _open(self, key: str) -> int:
        self.root.mkdir(parents=True, exist_ok=True)
        return os.open(self.root / f"{keyfile(key)}.pace", os.O_RDWR | os.O_CREAT, 0o600)

    def _block_path(self, key: str) -> Path:
        return self.root / f"{keyfile(key)}.block"

    def _read_block(self, key: str) -> tuple[float | None, str]:
        try:
            record = json.loads(self._block_path(key).read_text(encoding="utf-8"))
            return float(record["until"]), str(record["reason"])
        except (FileNotFoundError, ValueError, KeyError, TypeError):
            return None, ""

    def _write_block(self, key: str, until: float, reason: str) -> None:
        path = self._block_path(key)
        tmp = path.with_suffix(".block.tmp")
        tmp.write_text(json.dumps({"until": until, "reason": reason}), encoding="utf-8")
        tmp.replace(path)


def _read(fd: int) -> float:
    try:
        return float(os.pread(fd, 64, 0))
    except ValueError:
        return 0.0
