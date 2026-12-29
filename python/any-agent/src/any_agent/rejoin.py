from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Callable


class Rejoin:
    def __init__(self, cap: int, emit: Callable[[bytes], None]) -> None:
        self.cap, self.emit = cap, emit
        self.pieces: list[bytes] = []

    def add(self, raw: bytes) -> None:
        if len(raw) >= self.cap and not raw.endswith(b"\n"):
            self.pieces.append(raw)
            return
        self.pieces.append(raw)
        self.flush()

    def flush(self) -> None:
        whole = b"".join(self.pieces)
        self.pieces.clear()
        if whole:
            self.emit(whole)
