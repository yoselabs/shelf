from __future__ import annotations

import json
import math
import statistics
from dataclasses import dataclass
from typing import TYPE_CHECKING

from gate_runner.queue_ticket import lock_held

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

MAX_AGE = 300.0


@dataclass(frozen=True)
class InvalidTicket:
    reason: object


@dataclass(frozen=True)
class Ticket:
    pid: int
    created: float
    seconds: float
    background: bool
    priority: bool
    ns: str | None = None
    lock: bool = False


def read_ticket(path: Path) -> Ticket | InvalidTicket:
    try:
        row: dict[str, object] = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        return InvalidTicket(error)
    if not isinstance(row, dict):
        return InvalidTicket(row)
    pid, created, seconds, background = (row.get(key) for key in ("pid", "created", "seconds", "background"))
    priority = row.get("priority", False)
    if (
        not isinstance(pid, int)
        or not isinstance(created, (int, float))
        or not isinstance(seconds, (int, float))
        or not isinstance(background, bool)
        or not isinstance(priority, bool)
    ):
        return InvalidTicket(row)
    ns = row.get("ns")
    return Ticket(
        pid, float(created), float(seconds), background, priority, ns if isinstance(ns, str) else None, lock=row.get("lock") is True
    )


def _waiting(path: Path, row: Ticket, alive: Callable[[int], bool], namespace: str | None) -> bool:
    if row.lock:
        return lock_held(path)
    if row.pid <= 1:
        return False
    if row.ns is not None and namespace is not None and row.ns != namespace:
        return True
    return alive(row.pid)


def order(root: Path, *, now: float, alive: Callable[[int], bool], namespace: str | None = None) -> list[Path]:
    ranked: list[tuple[tuple[float, ...], Path]] = []
    for path in sorted(root.glob("*.json")):
        row = read_ticket(path)
        if isinstance(row, InvalidTicket) or not _waiting(path, row, alive, namespace) or not math.isfinite(row.created + row.seconds):
            continue
        rank = (0.0, row.created, 0.0) if now - row.created >= MAX_AGE else (1.0 + row.background, row.seconds, row.created)
        ranked.append(((-1.0, row.created, 0.0) if row.priority else rank, path))
    return [path for _, path in sorted(ranked, key=lambda item: (item[0], item[1].name))]


def estimate(history: Path, suites: int) -> float:
    try:
        text = history.read_text(encoding="utf-8")
    except OSError:
        return float(suites * 60)
    samples: list[float] = []
    for line in text.splitlines()[-100:]:
        sample = _sample(line)
        if isinstance(sample, float):
            samples.append(sample)
    return suites * (statistics.median(samples) if samples else 60.0)


def _sample(line: str) -> float | InvalidTicket:
    try:
        row = json.loads(line)
        count = row["suites_run"]
        waits = row.get("test_step_wait_seconds")
        seconds = (
            sum(row["steps"][name]["seconds"] - wait for name, wait in waits.items())
            if waits
            else row["steps"]["test"]["seconds"] - row.get("test_wait_seconds", 0)
        )
        return float(seconds / count) if count > 0 and seconds > 0 and math.isfinite(seconds) else InvalidTicket(row)
    except (ValueError, KeyError, TypeError) as error:
        return InvalidTicket(error)
