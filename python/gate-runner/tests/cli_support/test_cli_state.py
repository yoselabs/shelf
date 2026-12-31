from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

import pytest
from gate_runner.cli_state import finish_gate

if TYPE_CHECKING:
    from pathlib import Path


@dataclass
class FinishedRun:
    states: list[str] = field(default_factory=list)
    verdict: str = "pass"

    def finish(self, state: str) -> None:
        self.states.append(state)

    def skipped_unproven(self) -> list[str]:
        return []


@pytest.mark.parametrize(
    ("code", "reason", "state"),
    [(0, "", "ok"), (0, "not judged: machine overloaded", "not judged"), (1, "not judged: machine overloaded", "FAIL (exit 1)")],
)
def test_gate_history_does_not_save_nonjudgment_as_a_pass(tmp_path: Path, code: int, reason: str, state: str) -> None:
    pending = tmp_path / "unjudged"
    pending.write_text(reason)
    run = FinishedRun()
    messages: list[str] = []
    assert finish_gate(run, code, pending, messages.append) == code
    assert run.states == [state]
    assert messages == ([reason] if code == 0 and reason else [])
