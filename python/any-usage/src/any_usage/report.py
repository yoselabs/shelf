from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import TYPE_CHECKING

from any_usage.row import RESERVED

if TYPE_CHECKING:
    from collections.abc import Iterable, Sequence

    from any_usage.row import Row

_ZERO = Decimal(0)


@dataclass(frozen=True, slots=True)
class Spend:
    settled: Decimal
    reserved: Decimal
    unknown: int

    @property
    def total(self) -> Decimal:
        return self.settled + self.reserved


@dataclass(frozen=True, slots=True)
class Line:
    license: str
    model: str
    launches: int
    done: int
    on_credits: int
    accepted: int
    input: int | None
    cached: int | None
    output: int | None
    requests: int | None
    seconds: float | None
    cost_usd: Decimal | None
    last_at: float


def spent(rows: Iterable[Row], name: str, since: float) -> Spend:
    settled, reserved, unknown = _ZERO, _ZERO, 0
    for row in rows:
        if row.license != name:
            continue
        if row.state == RESERVED:
            reserved += row.reserved_usd or _ZERO
        elif row.cost_usd is None or row.state == "unknown":
            unknown += 1
            reserved += row.reserved_usd or _ZERO
        elif row.at >= since:
            settled += row.cost_usd
    return Spend(settled, reserved, unknown)


def _whole(values: Sequence[int | None]) -> int | None:
    known = [value for value in values if value is not None]
    return sum(known) if len(known) == len(values) else None


def _line(name: str, model: str, rows: Sequence[Row]) -> Line:
    seconds = [row.seconds for row in rows if row.seconds is not None]
    costs = [row.cost_usd for row in rows if row.cost_usd is not None]
    return Line(
        license=name,
        model=model,
        launches=len(rows),
        done=sum(1 for row in rows if row.state == "done"),
        on_credits=sum(1 for row in rows if row.on_credits),
        accepted=sum(1 for row in rows if row.disposition == "accepted"),
        input=_whole([row.input for row in rows]),
        cached=_whole([row.cached for row in rows]),
        output=_whole([row.output for row in rows]),
        requests=_whole([row.requests for row in rows]),
        seconds=sum(seconds) if len(seconds) == len(rows) else None,
        cost_usd=sum(costs, _ZERO) if len(costs) == len(rows) else None,
        last_at=max(row.at for row in rows),
    )


def report(rows: Iterable[Row]) -> tuple[Line, ...]:
    groups: dict[tuple[str, str], list[Row]] = {}
    for row in rows:
        groups.setdefault((row.license, row.model), []).append(row)
    return tuple(_line(name, model, groups[name, model]) for name, model in sorted(groups))
