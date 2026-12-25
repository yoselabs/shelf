from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum

Clock = Callable[[], float]

__all__ = ["Budget", "Cause", "Ceiling", "Clock", "Rates", "Row", "Verdict"]

_PER_MILLION = Decimal(1_000_000)


def _positive(name: str, value: Decimal) -> Decimal:
    if not value.is_finite() or value <= 0:
        message = f"{name} must be a positive finite amount, got {value!r}"
        raise ValueError(message)
    return value


class Cause(StrEnum):
    TURN_CEILING = "turn_ceiling"
    RUN_CEILING = "run_ceiling"
    UNPRICED = "unpriced"


@dataclass(frozen=True, slots=True)
class Ceiling:
    turn: Decimal | None = None
    run: Decimal | None = None

    def __post_init__(self) -> None:
        if self.turn is None and self.run is None:
            message = "a ceiling needs a turn amount, a run amount or both"
            raise ValueError(message)
        for name, value in (("turn", self.turn), ("run", self.run)):
            if value is not None:
                _positive(name, value)


@dataclass(frozen=True, slots=True)
class Rates:
    input: Decimal
    output: Decimal
    cached: Decimal | None = None

    def __post_init__(self) -> None:
        for name, value in (("input", self.input), ("output", self.output), ("cached", self.cached)):
            if value is not None and (not value.is_finite() or value < 0):
                message = f"{name} rate must be a finite amount, not negative, got {value!r}"
                raise ValueError(message)

    def price(self, *, input: int | None, output: int | None, cached: int | None = None) -> Decimal | None:  # noqa: A002
        if input is None or output is None:
            return None
        served = cached or 0
        if min(input, output, served) < 0 or served > input:
            message = "token counts must not be negative and cached cannot exceed input"
            raise ValueError(message)
        cached_rate = self.input if self.cached is None else self.cached
        return ((input - served) * self.input + served * cached_rate + output * self.output) / _PER_MILLION


@dataclass(frozen=True, slots=True)
class Row:
    run_id: str
    turn: int
    amount: Decimal | None
    at: float

    def to_json(self) -> dict[str, str | int | float | None]:
        return {"run_id": self.run_id, "turn": self.turn, "amount": None if self.amount is None else str(self.amount), "at": self.at}

    @classmethod
    def from_json(cls, data: Mapping[str, str | int | float | None]) -> Row:
        amount, turn, at = data["amount"], data["turn"], data["at"]
        if not isinstance(turn, int) or not isinstance(at, int | float) or not isinstance(data["run_id"], str):
            message = f"not a spend row: {dict(data)!r}"
            raise TypeError(message)
        return cls(data["run_id"], turn, None if amount is None else Decimal(str(amount)), float(at))


@dataclass(frozen=True, slots=True)
class Verdict:
    cause: Cause | None
    run_id: str
    turn: int
    turn_spend: Decimal | None
    run_spend: Decimal
    ceiling: Ceiling

    @property
    def stop(self) -> bool:
        return self.cause is not None


class Budget:
    def __init__(self, ceiling: Ceiling, clock: Clock, rows: Iterable[Row] = ()) -> None:
        self._ceiling = ceiling
        self._clock = clock
        self._rows: list[Row] = list(rows)

    @property
    def rows(self) -> tuple[Row, ...]:
        return tuple(self._rows)

    def spent(self, run_id: str) -> Decimal:
        return sum((r.amount for r in self._rows if r.run_id == run_id and r.amount is not None), Decimal(0))

    def admit(self, run_id: str) -> Verdict:
        turns = [r for r in self._rows if r.run_id == run_id]
        spent = self.spent(run_id)
        cause = None
        if any(r.amount is None for r in turns):
            cause = Cause.UNPRICED
        elif self._ceiling.run is not None and spent >= self._ceiling.run:
            cause = Cause.RUN_CEILING
        return Verdict(cause, run_id, len(turns), None, spent, self._ceiling)

    def record(self, run_id: str, amount: Decimal | None) -> Verdict:
        if amount is not None and (not amount.is_finite() or amount < 0):
            message = f"a turn's cost cannot be negative or not finite, got {amount!r}"
            raise ValueError(message)
        turn = 1 + sum(1 for r in self._rows if r.run_id == run_id)
        self._rows.append(Row(run_id, turn, amount, self._clock()))
        spent = self.spent(run_id)
        return Verdict(self._cause(run_id, amount, spent), run_id, turn, amount, spent, self._ceiling)

    def _cause(self, run_id: str, amount: Decimal | None, spent: Decimal) -> Cause | None:
        if any(r.amount is None for r in self._rows if r.run_id == run_id):
            return Cause.UNPRICED
        if self._ceiling.turn is not None and amount is not None and amount > self._ceiling.turn:
            return Cause.TURN_CEILING
        if self._ceiling.run is not None and spent > self._ceiling.run:
            return Cause.RUN_CEILING
        return None
