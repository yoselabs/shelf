"""Spend accounting for runs: a typed ledger of what each turn cost and a ceiling that says stop.

A cost cap inside a harness only reports overspend after the turn that crossed it, so the verdict here is a detector with an honest
bound: at most one turn over. Nothing here reads a file, a process or the real time, and no price is baked in: the caller supplies the
`Rates` (or the harness's own total). Unknown spend is not zero: it is kept as unknown, and a run with unknown spend cannot be judged.
Stdlib only.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum

Clock = Callable[[], float]
"""Epoch seconds (`time.time`, or a fake): rows are durable, so the clock is the wall clock."""

__all__ = ["Budget", "Cause", "Ceiling", "Clock", "Rates", "Row", "Verdict"]

_PER_MILLION = Decimal(1_000_000)


def _positive(name: str, value: Decimal) -> Decimal:
    if not value.is_finite() or value <= 0:
        message = f"{name} must be a positive finite amount, got {value!r}"
        raise ValueError(message)
    return value


class Cause(StrEnum):
    """Why a verdict says stop."""

    TURN_CEILING = "turn_ceiling"  # the turn just recorded cost more than the per-turn ceiling
    RUN_CEILING = "run_ceiling"  # the run's known spend passed (record) or reached (admit) the per-run ceiling
    UNPRICED = "unpriced"  # a turn of this run has no known cost, so the run cannot be judged


@dataclass(frozen=True, slots=True)
class Ceiling:
    """The most one turn (`turn`) and one run (`run`) may cost, in the caller's currency. At least one is set."""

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
    """What a million tokens cost, supplied by the caller (`input`, `output`, and `cached` for the cached part of the input)."""

    input: Decimal
    output: Decimal
    cached: Decimal | None = None

    def __post_init__(self) -> None:
        for name, value in (("input", self.input), ("output", self.output), ("cached", self.cached)):
            if value is not None and (not value.is_finite() or value < 0):
                message = f"{name} rate must be a finite amount, not negative, got {value!r}"
                raise ValueError(message)

    def price(self, *, input: int | None, output: int | None, cached: int | None = None) -> Decimal | None:  # noqa: A002
        """The cost of one turn. `input` includes the `cached` part. None when input or output tokens are unknown; unknown cached
        tokens count as none cached (full input rate), so the price is never an underestimate."""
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
    """One turn's spend: `amount` is None when the cost was not reported (not zero)."""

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
    """What the ceiling decided. `cause` is None when the run may go on; `turn` is the turn recorded (0 from `admit` before any turn)."""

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
    """A held ledger and ceiling: `admit` before a turn, `record` after it. Rows are kept in memory; persist them with `Row.to_json`."""

    def __init__(self, ceiling: Ceiling, clock: Clock, rows: Iterable[Row] = ()) -> None:
        self._ceiling = ceiling
        self._clock = clock
        self._rows: list[Row] = list(rows)

    @property
    def rows(self) -> tuple[Row, ...]:
        return tuple(self._rows)

    def spent(self, run_id: str) -> Decimal:
        """The known spend of the run; unknown turns add nothing here (see `Verdict` and `Cause.UNPRICED`)."""
        return sum((r.amount for r in self._rows if r.run_id == run_id and r.amount is not None), Decimal(0))

    def admit(self, run_id: str) -> Verdict:
        """Before a turn: may the run start another? Stops when the run ceiling is already reached or a past turn is unpriced."""
        turns = [r for r in self._rows if r.run_id == run_id]
        spent = self.spent(run_id)
        cause = None
        if any(r.amount is None for r in turns):
            cause = Cause.UNPRICED
        elif self._ceiling.run is not None and spent >= self._ceiling.run:
            cause = Cause.RUN_CEILING
        return Verdict(cause, run_id, len(turns), None, spent, self._ceiling)

    def record(self, run_id: str, amount: Decimal | None) -> Verdict:
        """After a turn: keep its row (None = cost not reported) and judge it. The row is kept whatever the verdict."""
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
