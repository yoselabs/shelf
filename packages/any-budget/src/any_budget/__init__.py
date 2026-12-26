from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum
from threading import RLock

Clock = Callable[[], float]

__all__ = ["Budget", "Cause", "Ceiling", "Clock", "Grant", "Rates", "Row", "Verdict"]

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


@dataclass(frozen=True, slots=True)
class Grant:
    """What `reserve` allows one attempt to spend: `amount` is zero (and `cause` says why) when the run may not go on."""

    hold_id: str
    run_id: str
    amount: Decimal
    cause: Cause | None

    @property
    def stop(self) -> bool:
        return self.cause is not None


class Budget:
    """Thread-safe: every read and write of the rows and holds is under one lock."""

    def __init__(self, ceiling: Ceiling, clock: Clock, rows: Iterable[Row] = ()) -> None:
        self._ceiling = ceiling
        self._clock = clock
        self._rows: list[Row] = list(rows)
        self._lock = RLock()
        self._holds: dict[str, Grant] = {}
        self._settled: dict[str, Verdict] = {}

    @property
    def rows(self) -> tuple[Row, ...]:
        return tuple(self._rows)

    def spent(self, run_id: str) -> Decimal:
        return sum((r.amount for r in self._rows if r.run_id == run_id and r.amount is not None), Decimal(0))

    def admit(self, run_id: str) -> Verdict:
        with self._lock:
            return self._admit(run_id)

    def _admit(self, run_id: str) -> Verdict:
        turns = [r for r in self._rows if r.run_id == run_id]
        spent = self.spent(run_id)
        cause = None
        if any(r.amount is None for r in turns):
            cause = Cause.UNPRICED
        elif self._ceiling.run is not None and spent >= self._ceiling.run:
            cause = Cause.RUN_CEILING
        return Verdict(cause, run_id, len(turns), None, spent, self._ceiling)

    def record(self, run_id: str, amount: Decimal | None) -> Verdict:
        with self._lock:
            return self._record(run_id, amount)

    def held(self, run_id: str) -> Decimal:
        with self._lock:
            return sum((g.amount for g in self._holds.values() if g.run_id == run_id), Decimal(0))

    def reserve(self, run_id: str, hold_id: str, cap: Decimal | None = None) -> Grant:
        """Hold money for one attempt: min(cap, run ceiling - spent - open holds). `cap` defaults to the turn ceiling.

        Spend that is unknown blocks (amount 0, `Cause.UNPRICED`). The same `hold_id` returns its first grant."""
        with self._lock:
            if hold_id in self._holds or hold_id in self._settled:
                return self._holds.get(hold_id) or Grant(hold_id, run_id, Decimal(0), None)
            cap = self._ceiling.turn if cap is None else _positive("cap", cap)
            if cap is None:
                message = "reserve needs a cap: pass one or set a turn ceiling"
                raise ValueError(message)
            if self._ceiling.turn is not None:
                cap = min(cap, self._ceiling.turn)
            cause = self._admit(run_id).cause
            amount = Decimal(0)
            if cause is None:
                amount = cap
                if self._ceiling.run is not None:
                    amount = min(cap, self._ceiling.run - self.spent(run_id) - self.held(run_id))
                if amount <= 0:
                    amount, cause = Decimal(0), Cause.RUN_CEILING
            grant = Grant(hold_id, run_id, amount, cause)
            if amount > 0:
                self._holds[hold_id] = grant
            return grant

    def settle(self, hold_id: str, actual: Decimal | None) -> Verdict:
        """Release a hold and record what the attempt really cost (`None` = unknown). Settling again returns the first verdict."""
        with self._lock:
            if hold_id in self._settled:
                return self._settled[hold_id]
            if hold_id not in self._holds:
                raise KeyError(hold_id)
            verdict = self._record(self._holds[hold_id].run_id, actual)
            del self._holds[hold_id]
            self._settled[hold_id] = verdict
            return verdict

    def _record(self, run_id: str, amount: Decimal | None) -> Verdict:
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
