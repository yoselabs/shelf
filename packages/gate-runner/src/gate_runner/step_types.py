from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Step:
    name: str
    returncode: int
    seconds: int
    log: str
    stopped: bool = False
    log_path: str = ""


@dataclass(frozen=True)
class Report:
    steps: tuple[Step, ...]
    total: int
    queued: int = 0

    @property
    def failed(self) -> tuple[Step, ...]:
        return tuple(step for step in self.steps if step.returncode != 0 and not step.stopped)

    @property
    def not_judged(self) -> tuple[Step, ...]:
        return tuple(step for step in self.steps if step.stopped)
