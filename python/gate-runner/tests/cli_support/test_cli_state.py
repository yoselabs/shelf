from __future__ import annotations

from typing import TYPE_CHECKING
from unittest.mock import Mock

import pytest
from gate_runner.cli_state import finish_gate
from gate_runner.runlog import RunLog

if TYPE_CHECKING:
    from pathlib import Path


@pytest.mark.parametrize(
    ("code", "reason", "state"),
    [(0, "", "ok"), (0, "not judged: machine overloaded", "not judged"), (1, "not judged: machine overloaded", "FAIL (exit 1)")],
)
def test_gate_history_does_not_save_nonjudgment_as_a_pass(tmp_path: Path, code: int, reason: str, state: str) -> None:
    pending = tmp_path / "unjudged"
    pending.write_text(reason)
    run = Mock(spec=RunLog)
    run.skipped_unproven.return_value = []
    messages: list[str] = []
    assert finish_gate(run, code, pending, messages.append) == code
    run.finish.assert_called_once_with(state)
    assert messages == ([reason] if code == 0 and reason else [])
