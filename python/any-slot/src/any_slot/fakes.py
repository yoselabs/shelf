from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from any_slot.model import Check

if TYPE_CHECKING:
    from pathlib import Path

    from any_slot.model import Blame

__all__ = ["Script"]


@dataclass
class Script:
    inputs: tuple[str, ...] = ("deps.txt",)
    probe: bool = True
    prepares: int = 0
    readies: int = 0
    prepare_fails: list[Blame] = field(default_factory=list)
    ready_fails: list[Blame] = field(default_factory=list)
    broken_marker: str = "broken.flag"

    def prepare(self, path: Path) -> Check:
        self.prepares += 1
        if self.prepare_fails:
            return Check(ok=False, kind=self.prepare_fails.pop(0), output="prepare failed")
        (path / ".venv").mkdir(exist_ok=True)
        (path / ".venv" / "ok").write_text("installed", encoding="utf-8")
        return Check(ok=True)

    def ready(self, path: Path) -> Check:
        self.readies += 1
        if (path / self.broken_marker).exists() or not (path / ".venv" / "ok").exists():
            return Check(ok=False, kind="unknown", output="damaged")
        if self.ready_fails:
            return Check(ok=False, kind=self.ready_fails.pop(0), output="ready failed")
        return Check(ok=True)
