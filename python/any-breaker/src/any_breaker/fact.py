from __future__ import annotations

from dataclasses import dataclass, field
from types import MappingProxyType
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Mapping

OK = "ok"
RELEASE = "release"

_NO_RULES: Mapping[str, Rule] = MappingProxyType({})
_NO_OUTS: Mapping[str, Out] = MappingProxyType({})


@dataclass(frozen=True)
class Fact:
    kind: str
    ts: float
    key: str
    fp: str | None = None
    source: str | None = None
    until: float | None = None
    note: str = ""
    prefix: bool = False


@dataclass(frozen=True)
class Rule:
    n: int | None = None
    window_s: float | None = None
    distinct: int | None = None


@dataclass(frozen=True)
class Out:
    wait_s: float
    source: str = "guess"


@dataclass(frozen=True)
class Policy:
    n: int = 3
    window_s: float = 600.0
    distinct: int = 1
    ladder_s: tuple[float, ...] = (900.0, 1800.0, 3600.0)
    rules: Mapping[str, Rule] = field(default_factory=lambda: _NO_RULES)
    outs: Mapping[str, Out] = field(default_factory=lambda: _NO_OUTS)

    def __post_init__(self) -> None:
        if not self.ladder_s:
            msg = "ladder_s needs at least one rung"
            raise ValueError(msg)

    def rule(self, kind: str) -> tuple[int, float, int]:
        r = self.rules.get(kind, Rule())
        return (
            self.n if r.n is None else r.n,
            self.window_s if r.window_s is None else r.window_s,
            self.distinct if r.distinct is None else r.distinct,
        )
