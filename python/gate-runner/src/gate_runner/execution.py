from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from gate_runner.plan import detect
from gate_runner.runner import run_runner
from gate_runner.step_process import run_step

if TYPE_CHECKING:
    from collections.abc import Callable

    from gate_runner.plan import Resources
    from gate_runner.run_memory import MemoryProbe, RunMemory
    from gate_runner.runner import RunResult
    from gate_runner.step_process import StepInvocation


@dataclass(frozen=True)
class Execution:
    step: Callable[[StepInvocation], tuple[int, bool]] = run_step
    runner: Callable[..., RunResult] = run_runner
    memory: MemoryProbe | None = None
    watch: Callable[[RunMemory], None] | None = None
    resources: Callable[[], Resources] = detect
