from __future__ import annotations

from typing import TYPE_CHECKING

from gate_runner.run_memory import RunMemory
from gate_runner.suite_results import not_judged
from gate_runner.test_cancellation import TestCancellation

if TYPE_CHECKING:
    from collections.abc import Callable, Collection, Mapping
    from pathlib import Path

    from gate_runner.execution import Execution
    from gate_runner.step_types import Report


class StepAttempts:
    def __init__(
        self,
        env: Mapping[str, str],
        scratch: Path,
        execution: Execution,
        say: Callable[[str], None],
        cancellation: TestCancellation,
    ) -> None:
        self.env, self.scratch, self.execution, self.say = env, scratch, execution, say
        self.caller = cancellation.gate
        self.tests, self.checks = cancellation.tests, cancellation.checks
        self.stop, self.cancellation, self.memory = self.fresh("parallel")

    def fresh(self, name: str) -> tuple[TestCancellation, TestCancellation, RunMemory]:
        stop = TestCancellation(self.caller, (), ())
        cancellation = TestCancellation(stop, self.tests, self.checks)
        memory = RunMemory(stop, self.say, self.env, reading=self.execution.memory, watch=self.execution.watch)
        memory.env["GATE_RUNNER_UNJUDGED"] = str(self.scratch / f"{name}-unjudged")
        memory.prepare(self.scratch / f"{name}-memory-stop")
        return stop, cancellation, memory

    def retry(self, active: Collection[str]) -> bool:
        return self.memory.owns and bool(self.memory.reason) and len(active) > 1 and not self.caller.is_set()

    def serial(self, count: int) -> None:
        self.say(f"gate: over the run memory limit with {count} steps at once; running them one at a time")
        previous = self.memory
        self.stop, self.cancellation, self.memory = self.fresh("serial")
        self.memory.peak = previous.peak
        self.memory.serial_fallback = True

    def judged(self, report: Report) -> Report:
        if self.memory.reason:
            self.caller.set()
        pending = self.scratch / ("serial-unjudged" if self.memory.serial_fallback else "parallel-unjudged")
        if pending.is_file():
            not_judged(self.env, pending.read_text(encoding="utf-8"))
        return self.memory.judged(report)
