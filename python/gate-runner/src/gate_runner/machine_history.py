from __future__ import annotations

import fcntl
import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import IO, TYPE_CHECKING, TypedDict

from gate_runner.gate_lease import default_root

if TYPE_CHECKING:
    from collections.abc import Mapping

MAX_BYTES = 4 * 1024 * 1024


@dataclass(frozen=True)
class Unwritten:
    error: str


def path(env: Mapping[str, str]) -> Path:
    override = env.get("GATE_RUN_HISTORY")
    return Path(override) if override else default_root(env).parent / "gate-runner" / "runs.jsonl"


def append(target: Path, row: Mapping[str, object]) -> Unwritten | None:
    try:
        _append_locked(target, json.dumps(row, sort_keys=True) + "\n")
    except (OSError, ValueError, TypeError) as error:
        return Unwritten(str(error))
    return None


def _append_locked(target: Path, line: str) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.with_suffix(target.suffix + ".lock").open("a") as lock, target.open("a", encoding="utf-8") as sink:
        if _lock_now(lock) is None and sink.tell() >= MAX_BYTES:
            target.replace(target.with_suffix(target.suffix + ".1"))
            with target.open("a", encoding="utf-8") as fresh:
                fresh.write(line)
        else:
            sink.write(line)


def _lock_now(lock: IO[str]) -> Unwritten | None:
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError as error:
        return Unwritten(str(error))
    return None


def metrics(folder: Path) -> dict[str, object] | Unwritten:
    try:
        value = json.loads((folder / "test.metrics.json").read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        return Unwritten(str(error))
    return value if isinstance(value, dict) else Unwritten("test metrics are not an object")


class _Metrics(TypedDict):
    wait_seconds: float
    suites_run: int
    suites_total: int
    step_wait_seconds: dict[str, float]


def record_metrics(env: Mapping[str, str], *, wait: float, ran: int, total: int) -> Unwritten | None:
    if not (folder := env.get("GATE_DETAIL_DIR")):
        return None
    try:
        _add_metrics(Path(folder) / "test.metrics.json", env.get("GATE_STEP", "test"), wait, ran, total)
    except (OSError, ValueError, TypeError, AttributeError, KeyError) as error:
        return Unwritten(str(error))
    return None


def _add_metrics(target: Path, step: str, wait: float, ran: int, total: int) -> None:
    with target.with_suffix(".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            row: _Metrics = json.loads(target.read_text(encoding="utf-8"))
        except FileNotFoundError:
            row = {"wait_seconds": 0.0, "suites_run": 0, "suites_total": 0, "step_wait_seconds": {}}
        row["wait_seconds"] += wait
        row["suites_run"] += ran
        row["suites_total"] += total
        steps = row["step_wait_seconds"]
        steps[step] = steps.get(step, 0.0) + wait
        part = target.with_suffix(".part")
        part.write_text(json.dumps(row), encoding="utf-8")
        part.replace(target)


def record_pool(env: Mapping[str, str], decision: Mapping[str, object]) -> Unwritten | None:
    if not (folder := env.get("GATE_DETAIL_DIR")):
        return None
    try:
        line = json.dumps({**decision, "step": env.get("GATE_STEP")}) + "\n"
        with (Path(folder) / "test.pools.jsonl").open("a", encoding="utf-8") as sink:
            sink.write(line)
    except (OSError, ValueError, TypeError) as error:
        return Unwritten(str(error))
    return None


def pools(folder: Path) -> list[dict[str, object]]:
    target = folder / "test.pools.jsonl"
    found: list[dict[str, object]] = []
    try:
        lines = target.read_text(encoding="utf-8").splitlines()
    except FileNotFoundError:
        return found
    except (OSError, UnicodeError) as error:
        sys.stderr.write(f"gate-runner: could not read {target}: {error}\n")
        return found
    for number, line in enumerate(lines, start=1):
        try:
            value = json.loads(line)
        except (ValueError, TypeError) as error:
            sys.stderr.write(f"gate-runner: invalid {target}:{number}; omitting pool decision: {error}\n")
        else:
            if isinstance(value, dict):
                found.append(value)
            else:
                sys.stderr.write(f"gate-runner: invalid {target}:{number}; omitting pool decision: not an object\n")
    return found
