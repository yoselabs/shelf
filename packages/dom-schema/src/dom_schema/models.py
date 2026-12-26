from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum


class Yield(StrEnum):
    OK = "ok"
    EMPTY = "empty"
    ROT = "rot"


@dataclass(slots=True, frozen=True)
class Field:
    css: str
    attr: str | None = None
    strip_prefix: str | None = None
    required: bool = False


@dataclass(slots=True, frozen=True)
class Schema:
    container: str
    row: str
    fields: dict[str, Field]
    pair_with: str | None = None


@dataclass(slots=True, frozen=True)
class Extraction:
    verdict: Yield
    rows: tuple[dict[str, str], ...] = ()
    missing: dict[str, int] = field(default_factory=dict)

    def __bool__(self) -> bool:
        return self.verdict is Yield.OK

    @property
    def is_rot(self) -> bool:
        return self.verdict is Yield.ROT
