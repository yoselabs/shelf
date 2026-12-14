"""The clean-clone audit announces a long stage while it runs (shelf-nbmm.30)."""

from __future__ import annotations

import subprocess
import threading
import time
from types import SimpleNamespace
from typing import TYPE_CHECKING

import pytest
from blueprint.concerns.gate import gate_clone
from blueprint.model import Context, Profile, Verdict

if TYPE_CHECKING:
    from pathlib import Path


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

        def join(*, timeout: float) -> None:
            assert args[0].stopped
            assert 0 < timeout <= 5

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


@pytest.mark.parametrize("error_type", [OSError, ValueError])
@pytest.mark.parametrize("operation", ["write", "flush"])
@pytest.mark.parametrize("failure", [RuntimeError, KeyboardInterrupt])
def test_broken_stage_notices_preserve_the_stage_failure(
    monkeypatch: pytest.MonkeyPatch, error_type: type[Exception], operation: str, failure: type[BaseException]
) -> None:
    def broken(*args: object) -> None:
        msg = "stderr unavailable"
        raise error_type(msg)

    stream = SimpleNamespace(write=broken if operation == "write" else lambda _: None, flush=broken)
    monkeypatch.setattr(gate_clone, "sys", SimpleNamespace(stderr=stream))
    original = failure("stage failed")
    timings = gate_clone._CloneTimings()
    with pytest.raises(failure) as caught, timings.stage("gate"):
        raise original
    assert caught.value is original
    assert len(timings.stages) == 1


@pytest.mark.parametrize("broken", [False, True])
def test_real_heartbeat_prints_and_stops_on_event(monkeypatch: pytest.MonkeyPatch, *, broken: bool) -> None:
    printed = threading.Event()
    stopped = threading.Event()
    messages: list[str] = []

    def write(line: str) -> None:
        messages.append(line)
        printed.set()
        if broken:
            msg = "closed stderr"
            raise ValueError(msg)

    monkeypatch.setattr(gate_clone, "_CLONE_HEARTBEAT", 0.001)
    monkeypatch.setattr(gate_clone, "sys", SimpleNamespace(stderr=SimpleNamespace(write=write, flush=lambda: None)))
    stage = gate_clone._CloneStage("check", time.monotonic())
    monitor = threading.Thread(target=stage.heartbeat, args=(stopped,), daemon=True)
    monitor.start()
    try:
        assert printed.wait(2)
        # A second notice proves a failed write did not kill the heartbeat.
        printed.clear()
        assert printed.wait(2)
    finally:
        stopped.set()
        monitor.join(timeout=2)
    assert not monitor.is_alive()
    assert len(messages) >= 2
    assert all(line.startswith("stage check: still running ") for line in messages)


def test_clone_heartbeat_matches_gate_runner() -> None:
    heartbeat = pytest.importorskip("gate_runner.heartbeat")
    assert gate_clone._CLONE_HEARTBEAT == heartbeat.HEARTBEAT
