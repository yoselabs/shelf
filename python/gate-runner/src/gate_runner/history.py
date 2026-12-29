from __future__ import annotations

import json
import statistics
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence
    from pathlib import Path

__all__ = ["HISTORY", "RUN", "append", "read", "top_steps", "trend"]

HISTORY = "history.jsonl"
RUN = "<run>"


def append(root: Path, rows: Sequence[Mapping[str, object]]) -> None:
    text = "".join(json.dumps(row, sort_keys=True) + "\n" for row in rows)
    try:
        with (root / HISTORY).open("a", encoding="utf-8") as sink:
            sink.write(text)
    except OSError:
        return


def read(root: Path) -> list[dict[str, object]]:
    try:
        text = (root / HISTORY).read_text(encoding="utf-8", errors="replace")  # lossy-ok: display
    except FileNotFoundError:
        return []
    rows: list[dict[str, object]] = []
    for line in text.splitlines():
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(row, dict):
            rows.append(row)
    return rows


def _seconds(rows: Sequence[Mapping[str, object]], step: str) -> list[int]:
    ran = (row for row in rows if row.get("step") == step and row.get("status") in ("pass", "FAIL", "fail"))
    return [secs for row in ran if isinstance(secs := row.get("seconds"), int)]


def trend(rows: Sequence[Mapping[str, object]], step: str) -> list[int]:
    return _seconds(rows, step)


def top_steps(rows: Sequence[Mapping[str, object]], count: int) -> list[tuple[str, float, int]]:
    names = {str(row["step"]) for row in rows if "step" in row} - {RUN}
    means = [(name, statistics.fmean(secs), len(secs)) for name in names if (secs := _seconds(rows, name))]
    return sorted(means, key=lambda item: -item[1])[:count]
