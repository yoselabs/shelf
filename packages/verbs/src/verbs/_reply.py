from __future__ import annotations

from dataclasses import dataclass
from typing import Generic, TypeVar

T = TypeVar("T")


@dataclass(frozen=True, slots=True)
class Reply(Generic[T]):
    value: T
    exit_code: int | None = None


def unwrap(value: object) -> object:
    return value.value if isinstance(value, Reply) else value
