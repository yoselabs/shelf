from __future__ import annotations

import asyncio
import json
import os
import sys
import threading
import time
from dataclasses import dataclass, replace
from pathlib import Path
from typing import TYPE_CHECKING

from async_scope import to_thread_joined
from stream_proc import proctable

from gate_runner import machine_history
from gate_runner.linux_memory import run_limit
from gate_runner.release_env import forget_retry
from gate_runner.suite_results import not_judged

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

    from stream_proc.procfs import Proc

    from gate_runner.step_types import Report

OWNER = "GATE_RUNNER_MEMORY_OWNER"
STOP_FILE = "GATE_RUNNER_MEMORY_STOP"
SAMPLE_SECONDS = 0.2
LARGEST_PROCESSES = 5


def read_table() -> dict[int, Proc] | None:
    if not proctable.has_table():
        return None
    rows = proctable.table()
    return rows if os.getpid() in rows else None


def memory_notice(line: str) -> None:
    sys.stderr.write(f"{line}\n")
    sys.stderr.flush()


@dataclass(frozen=True)
class MemoryProbe:
    read: Callable[[], dict[int, Proc] | None]
    clock: Callable[[], float]
    limit: int


def probe() -> MemoryProbe:
    return MemoryProbe(read_table, time.monotonic, run_limit() if proctable.has_table() else 0)


class RunMemory:
    def __init__(
        self,
        stop: threading.Event,
        say: Callable[[str], None],
        env: Mapping[str, str],
        *,
        reading: MemoryProbe | None = None,
        watch: Callable[[RunMemory], None] | None = None,
    ) -> None:
        self.stop = stop
        self.say = say
        self.env = dict(env)
        self.probe = reading if reading is not None else probe()
        self.watch = watch
        self.peak = 0
        self.serial_fallback = False
        self.owns = True
        self.warned = False
        self.pending: Path | None = None
        self.done = threading.Event()
        self.started = self.probe.clock()

    @property
    def reason(self) -> str:
        if self.pending is None:
            return ""
        try:
            return self.pending.read_text(encoding="utf-8")
        except FileNotFoundError:
            return ""

    def prepare(self, pending: Path) -> None:
        rows = self.probe.read()
        owner, _, start = self.env.get(OWNER, "").partition(":")
        if rows is None and owner and self.env.get(STOP_FILE):
            self.owns = False
            self.pending = Path(self.env[STOP_FILE])
            return
        ancestor = rows.get(int(owner)) if rows is not None and owner.isdecimal() else None
        if rows is not None and ancestor is not None and ancestor.start == start and ancestor.pid != os.getpid():
            family = proctable.descendants(ancestor.pid, rows)
            if any(row.pid == os.getpid() for row in family) and self.env.get(STOP_FILE):
                self.owns = False
                self.pending = Path(self.env[STOP_FILE])
                return
        self.pending = pending
        own = rows.get(os.getpid()) if rows is not None else None
        self.env[OWNER] = f"{os.getpid()}:{own.start if own else ''}"
        self.env[STOP_FILE] = str(pending)

    def sample(self) -> None:
        if not self.owns:
            return
        rows = self.probe.read()
        if rows is None:
            if not self.warned:
                self.say("gate: no process table: the run memory limit cannot be enforced")
                self.warned = True
            return
        own = rows.get(os.getpid())
        family = [*([own] if own is not None else []), *proctable.descendants(os.getpid(), rows)]
        held = sum(row.rss for row in family)
        self.peak = max(self.peak, held)
        if self.reason or held <= self.probe.limit:
            return
        largest = "; ".join(
            f"pid {row.pid} {row.cmd!r}: {row.rss} bytes"
            for row in sorted(family, key=lambda row: row.rss, reverse=True)[:LARGEST_PROCESSES]
        )
        reason = f"gate: run process tree held {held} bytes resident, limit {self.probe.limit} bytes; largest: {largest}"
        try:
            if self.pending is not None:
                self.pending.write_text(reason, encoding="utf-8")
        finally:
            self.stop.set()
        self.say(reason)
        not_judged(self.env, "run memory limit exceeded")

    def run[T](self, operation: Callable[[], T]) -> T:
        self.sample()
        try:
            return asyncio.run(self._run_joined(operation))
        finally:
            self.done.set()
            self.sample()
            if self.reason:
                forget_retry(self.env)
            self.record()

    async def _run_joined[T](self, operation: Callable[[], T]) -> T:
        monitor: asyncio.Task[None] | None = None
        if self.owns and not self.warned:
            monitor = asyncio.create_task(to_thread_joined(self._monitor))
        try:
            return await self._operate(operation)
        finally:
            self.done.set()
            if monitor is not None:
                await monitor

    async def _operate[T](self, operation: Callable[[], T]) -> T:
        work = asyncio.create_task(to_thread_joined(operation))
        try:
            return await asyncio.shield(work)
        finally:
            if sys.exception() is not None:
                self.stop.set()
            if not work.done():
                self.stop.set()
                work.cancel()
                await work

    def _monitor(self) -> None:
        if self.watch is None:
            self._watch()
        else:
            self.watch(self)

    def _watch(self) -> None:
        try:
            while not self.done.wait(SAMPLE_SECONDS):
                self.sample()
        finally:
            if sys.exception() is not None:
                self.stop.set()

    def judged(self, report: Report) -> Report:
        if not self.reason:
            return report
        return replace(
            report,
            steps=tuple(
                replace(step, stopped=True, log=f"not run {step.name}: run memory limit exceeded\n" + step.log) for step in report.steps
            ),
        )

    def record(self) -> None:
        if not self.owns:
            return
        metrics = {
            "peak_tree_rss_bytes": None if self.warned else self.peak,
            "memory_limit_bytes": self.probe.limit,
            "memory_serial_fallback": self.serial_fallback,
        }
        if folder := self.env.get("GATE_DETAIL_DIR"):
            (Path(folder) / "memory.json").write_text(json.dumps(metrics), encoding="utf-8")
        elif unwritten := machine_history.append(
            machine_history.path(self.env),
            {**metrics, "state": "not judged" if self.reason else "finished", "seconds": self.probe.clock() - self.started},
        ):
            self.say(f"gate: could not record run memory: {unwritten.error}")
