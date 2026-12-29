from __future__ import annotations

import secrets
from typing import Protocol
from uuid import UUID, uuid4


class Ids(Protocol):
    def hex(self) -> str: ...

    def uuid(self) -> str: ...

    def token(self, nbytes: int) -> str: ...


class NativeIds:
    def hex(self) -> str:
        return uuid4().hex

    def uuid(self) -> str:
        return str(uuid4())

    def token(self, nbytes: int) -> str:
        return secrets.token_hex(nbytes)


class SequenceIds:
    def __init__(self) -> None:
        self._count = 0

    def _next(self) -> int:
        self._count += 1
        return self._count

    def hex(self) -> str:
        return f"{self._next():032x}"

    def uuid(self) -> str:
        return str(UUID(int=self._next()))

    def token(self, nbytes: int) -> str:
        return f"{self._next():0{2 * nbytes}x}"[-2 * nbytes :] if nbytes > 0 else ""
