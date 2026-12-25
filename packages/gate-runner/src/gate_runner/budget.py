from __future__ import annotations

import math
from typing import TYPE_CHECKING

from gate_runner.history import RUN

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

__all__ = ["MIN_RUNS", "SLACK", "WINDOW", "measured"]

WINDOW = 20
MIN_RUNS = 5
SLACK = 1.25


def measured(rows: Sequence[Mapping[str, object]], ran: Sequence[str]) -> float | None:
    same = [
        secs
        for row in rows
        if row.get("step") == RUN
        and row.get("status") == "ok"
        and row.get("ran") == sorted(ran)
        and isinstance(secs := row.get("seconds"), int)
    ][-WINDOW:]
    if len(same) < MIN_RUNS:
        return None
    return sorted(same)[math.ceil(0.9 * len(same)) - 1] * SLACK


def gate_budget(given: float | None, rows: Sequence[Mapping[str, object]], ran: Sequence[str]) -> tuple[float, str]:
    if given is not None:
        return given, ""
    limit = measured(rows, ran)
    if limit is None:
        return float("inf"), ""
    runs = min(WINDOW, sum(1 for row in rows if row.get("step") == RUN and row.get("ran") == sorted(ran)))
    return limit, f"measured: p90 of the last {runs} runs of these steps, +25%"
