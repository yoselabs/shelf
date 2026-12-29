from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Collection, Generator


@dataclass
class Seen:
    files: set[str] = field(default_factory=set)
    everything: bool = False

    def touched_by(self, written: Collection[str]) -> bool:
        if self.everything:
            return True
        return any(w == f or w.startswith(f.rstrip("/") + "/") for f in self.files for w in written)


_NOW: ContextVar[Seen | None] = ContextVar("blueprint_reads", default=None)


@contextmanager
def watching() -> Generator[Seen]:
    seen = Seen()
    token = _NOW.set(seen)
    try:
        yield seen
    finally:
        _NOW.reset(token)


def file(rel: str) -> None:
    seen = _NOW.get()
    if seen is None:
        return
    if rel in {"", "."}:
        seen.everything = True
    else:
        seen.files.add(rel)


def everything() -> None:
    seen = _NOW.get()
    if seen is not None:
        seen.everything = True
