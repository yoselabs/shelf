"""The gate's time budget, measured from its own history instead of a fixed number (shelf-jeu3).

A fixed 180 s was below every real run (146-476 s), so its warning said nothing. The budget of a run is the p90 of the last `WINDOW`
green runs that ran the same steps, plus a quarter: a run slower than that warns, any other is silent, and so is a run with fewer than
`MIN_RUNS` comparable ones. A repo that wants its own number sets `--gate-budget` or `$GATE_BUDGET`, which wins.
"""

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
    """Seconds a run of exactly the steps `ran` may take: p90 of the last `WINDOW` green such runs times `SLACK`; None with too few."""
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
    """The gate's budget in seconds and where it came from: the repo's own, else measured from the history; infinite (silent) with none."""
    if given is not None:
        return given, ""
    limit = measured(rows, ran)
    if limit is None:
        return float("inf"), ""
    runs = min(WINDOW, sum(1 for row in rows if row.get("step") == RUN and row.get("ran") == sorted(ran)))
    return limit, f"measured: p90 of the last {runs} runs of these steps, +25%"
