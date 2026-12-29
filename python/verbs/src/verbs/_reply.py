from __future__ import annotations

from dataclasses import dataclass
from typing import TypeVar

T = TypeVar("T")


@dataclass(frozen=True, slots=True)
class Reply[T]:
    value: T
    exit_code: int | None = None


def unwrap(value: object) -> object:
    return value.value if isinstance(value, Reply) else value
