"""The gate's timing history: one JSON line per step per run in `<log root>/history.jsonl`, beside the run folders, never pruned.

`summary.json` keeps the newest runs only, so a slowdown over weeks could not be seen; the history is what a trend, a top list and a
measured budget (`budget.py`) read. A line is `{run, step, status, seconds, skip, load_start, load_end, sha, at}`; `skip` is the reason
a skipped step did not run, else empty. Lines are appended whole (one write each), so a reader skips a torn last line. Writing never
fails the gate.
"""

from __future__ import annotations

import json
import statistics
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence
    from pathlib import Path

__all__ = ["HISTORY", "RUN", "append", "read", "top_steps", "trend"]

HISTORY = "history.jsonl"
RUN = "<run>"  # the step name of the line that times the whole run (seconds, state in `status`, the steps that ran in `ran`)


def append(root: Path, rows: Sequence[Mapping[str, object]]) -> None:
    """Add `rows` to the history under `root`, one line each; a root that cannot be written costs the history, never the gate."""
    text = "".join(json.dumps(row, sort_keys=True) + "\n" for row in rows)
    try:
        with (root / HISTORY).open("a", encoding="utf-8") as sink:
            sink.write(text)
    except OSError:
        return


def read(root: Path) -> list[dict[str, object]]:
    """Every line of the history under `root`, oldest first; none (an empty list) when there is no file."""
    try:
        text = (root / HISTORY).read_text(encoding="utf-8", errors="replace")  # lossy-ok: display
    except FileNotFoundError:
        return []
    rows: list[dict[str, object]] = []
    for line in text.splitlines():
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue  # a torn line: the writer was killed mid-write
        if isinstance(row, dict):
            rows.append(row)
    return rows


def _seconds(rows: Sequence[Mapping[str, object]], step: str) -> list[int]:
    ran = (row for row in rows if row.get("step") == step and row.get("status") in ("pass", "FAIL"))
    return [secs for row in ran if isinstance(secs := row.get("seconds"), int)]


def trend(rows: Sequence[Mapping[str, object]], step: str) -> list[int]:
    """The seconds `step` took in each run that ran it, oldest first (a skipped or stopped run is not a timing)."""
    return _seconds(rows, step)


def top_steps(rows: Sequence[Mapping[str, object]], count: int) -> list[tuple[str, float, int]]:
    """`(step, mean seconds, runs)` for the `count` slowest steps by mean."""
    names = {str(row["step"]) for row in rows if "step" in row} - {RUN}
    means = [(name, statistics.fmean(secs), len(secs)) for name in names if (secs := _seconds(rows, name))]
    return sorted(means, key=lambda item: -item[1])[:count]
