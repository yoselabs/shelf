from __future__ import annotations

from dataclasses import dataclass
from typing import Literal


@dataclass(frozen=True)
class Stage:
    name: str
    returncode: int | None
    seconds: float
    stopped: Literal["wall", "idle", "stall", "stopped", "rss"] | None


def stage_ok(stage: Stage) -> bool:
    return stage.stopped is None and stage.returncode in {0, 5}
