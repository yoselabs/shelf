"""What the fold remembers, as plain data a checkpoint can carry through JSON."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import TYPE_CHECKING, cast

if TYPE_CHECKING:
    from collections.abc import Callable

KEEP_FAILURES = 3


def _build[T](cls: Callable[..., T], raw: object) -> T:
    return cls(**cast("dict[str, object]", raw))


@dataclass
class Strike:
    ts: float
    kind: str
    fp: str
    source: str | None


@dataclass
class Failure:
    ts: float
    kind: str
    note: str


@dataclass
class KeyState:
    streak: list[Strike] = field(default_factory=list)
    rung: int = 0
    until: float = 0.0
    kind: str | None = None
    fp: str | None = None
    evidence: str = ""
    source: str | None = None
    recent: list[Failure] = field(default_factory=list)
    last_ok: float = 0.0


@dataclass
class OutState:
    kind: str
    until: float
    source: str
    evidence: str
    ts: float


@dataclass
class State:
    """`ts` is the newest fact folded: a fact at or before it is already in. `keys` counts failures, `outs` holds whole-key outs."""

    ts: float = 0.0
    keys: dict[str, KeyState] = field(default_factory=dict)
    outs: dict[str, OutState] = field(default_factory=dict)

    def to_dict(self) -> dict[str, object]:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict[str, object]) -> State:
        raw_keys = cast("dict[str, dict[str, object]]", d.get("keys", {}))
        raw_outs = cast("dict[str, dict[str, object]]", d.get("outs", {}))
        keys = {k: _key_of(v) for k, v in raw_keys.items()}
        return cls(ts=cast("float", d.get("ts", 0.0)), keys=keys, outs={k: _build(OutState, v) for k, v in raw_outs.items()})


def _key_of(v: dict[str, object]) -> KeyState:
    return KeyState(
        streak=[_build(Strike, s) for s in cast("list[object]", v.get("streak", []))],
        rung=cast("int", v.get("rung", 0)),
        until=cast("float", v.get("until", 0.0)),
        kind=cast("str | None", v.get("kind")),
        fp=cast("str | None", v.get("fp")),
        evidence=cast("str", v.get("evidence", "")),
        source=cast("str | None", v.get("source")),
        recent=[_build(Failure, f) for f in cast("list[object]", v.get("recent", []))],
        last_ok=cast("float", v.get("last_ok", 0.0)),
    )
