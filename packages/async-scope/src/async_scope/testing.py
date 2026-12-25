from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator

__all__ = ["close_leaked_memory_streams"]


@pytest.fixture(autouse=True)
def close_leaked_memory_streams(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    from anyio.streams.memory import MemoryObjectReceiveStream  # noqa: PLC0415

    held: list[MemoryObjectReceiveStream[object]] = []
    original: Callable[..., None] = MemoryObjectReceiveStream.__init__

    def tracked(self: MemoryObjectReceiveStream[object], *args: object, **kwargs: object) -> None:
        original(self, *args, **kwargs)
        held.append(self)

    monkeypatch.setattr(MemoryObjectReceiveStream, "__init__", tracked)
    yield
    for stream in held:
        stream.close()
