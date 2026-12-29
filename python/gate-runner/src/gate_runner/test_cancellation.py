from __future__ import annotations

import threading
from dataclasses import replace
from typing import TYPE_CHECKING, override

from gate_runner.errors import StoppedError

if TYPE_CHECKING:
    from collections.abc import Callable, Collection, Mapping
    from pathlib import Path

    from gate_runner.step_types import Step


class TestCancellation(threading.Event):
    def __init__(self, gate: threading.Event, tests: Collection[str], checks: Collection[str]) -> None:
        super().__init__()
        if set(tests) & set(checks):
            message = "a test step cannot also be a static step"
            raise ValueError(message)
        self.gate = gate
        self.tests = tests
        self.checks = checks

    @override
    def is_set(self) -> bool:
        return super().is_set() or self.gate.is_set()

    def for_step(self, name: str) -> threading.Event:
        return self if name in self.tests else self.gate

    def finished(self, step: Step) -> None:
        if step.name in self.checks and step.returncode and not step.stopped:
            self.set()

    @staticmethod
    def raise_if_stopped(*, stopped: bool) -> None:
        if stopped:
            raise StoppedError

    def explain(
        self,
        results: dict[str, Step],
        folder: Path,
        *,
        labels: Mapping[str, str] | None,
        ended: Callable[[Step], None] | None,
        keep_logs: bool,
    ) -> None:
        failed = [name for name, step in results.items() if name in self.checks and step.returncode and not step.stopped]
        for name, step in results.items():
            if name not in self.tests or not step.stopped or not failed:
                continue
            shown = (labels or {}).get(name, name)
            reason = f"not run {shown}: cancelled after static failures: " + ", ".join((labels or {}).get(n, n) for n in failed)
            cancelled = replace(step, log=reason + "\n" + step.log, log_path=str(folder / f"{name}.log") if keep_logs else "")
            results[name] = cancelled
            (folder / f"{name}.log").write_text(cancelled.log, encoding="utf-8")
            if ended is not None:
                ended(cancelled)
