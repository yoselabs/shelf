"""The clean-clone audit announces a long stage while it runs (shelf-nbmm.30)."""

from __future__ import annotations

import subprocess
from types import SimpleNamespace
from typing import TYPE_CHECKING

from blueprint.concerns.gate import gate_clone
from blueprint.model import Context, Profile, Verdict

if TYPE_CHECKING:
    from pathlib import Path

    import pytest


def test_clean_clone_announces_long_stage_before_it_finishes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # shelf-nbmm.30: exercise the heartbeat without sleeping or starting a subprocess.
    ctx = Context(tmp_path, Profile("", (), (), (), None), env={"HOME": str(tmp_path)})
    clock = [0.0]
    messages: list[str] = []
    monitors: list[SimpleNamespace] = []

    class StageEvent:
        def __init__(self) -> None:
            self.stopped = False
            self.waits = 0

        def wait(self, seconds: float) -> bool:
            assert seconds == 30
            self.waits += 1
            clock[0] += seconds
            return self.waits > 2

        def set(self) -> None:
            self.stopped = True

    def monitor(*, target: object, args: tuple[StageEvent], daemon: bool) -> SimpleNamespace:
        assert daemon

        def join() -> None:
            assert args[0].stopped

        thread = SimpleNamespace(start=lambda: None, join=join, target=target, args=args)
        monitors.append(thread)
        return thread

    def stage_runner(
        self: Context, *argv: str, timeout: float = 120, cwd: Path | None = None, env: dict[str, str] | None = None
    ) -> subprocess.CompletedProcess[str]:
        assert messages == []
        thread = monitors[-1]
        thread.target(*thread.args)
        assert messages == ["stage check: still running 30s", "stage check: still running 60s"]
        clock[0] = 95
        return subprocess.CompletedProcess(argv, 0, "", "")

    monkeypatch.setattr(gate_clone, "threading", SimpleNamespace(Event=StageEvent, Thread=monitor))
    monkeypatch.setattr(gate_clone, "time", SimpleNamespace(monotonic=lambda: clock[0]))
    monkeypatch.setattr(gate_clone, "_clone_notice", messages.append)
    monkeypatch.setattr(Context, "run", stage_runner)
    finding = gate_clone._gate_in(ctx, tmp_path, 100)
    assert finding.verdict is Verdict.PASSING
    assert messages[-1] == "stage check: pass 95s"
    assert len(monitors) == 1
