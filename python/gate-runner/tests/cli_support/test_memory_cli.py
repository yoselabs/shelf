from __future__ import annotations

import io
import json
import os
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Protocol

import pytest
from gate_runner import inputs, run_memory
from gate_runner.cli import main
from gate_runner.execution import Execution
from gate_runner.receipts import Receipts
from gate_runner.runner import RunResult
from stream_proc.procfs import Proc

from . import run_gate_cli

if TYPE_CHECKING:
    from gate_runner.step_process import StepInvocation


class Git(Protocol):
    root: Path
    env: dict[str, str]

    def git(self, *args: str) -> str: ...

    def write(self, rel: str, text: str) -> None: ...


LIMIT = 1000
UNDER = 500
OVER = 1200


@dataclass
class HeldMemory:
    amounts: list[int]
    probe: run_memory.MemoryProbe

    def changed(self, rss: int) -> None:
        self.amounts[0] = rss


@pytest.fixture
def held() -> HeldMemory:
    memory = [UNDER]

    def read() -> dict[int, Proc]:
        row = Proc(os.getpid(), 1, 1, 1, "start", "R", cmd="gate", rss=memory[0])
        return {row.pid: row}

    return HeldMemory(memory, run_memory.MemoryProbe(read, lambda: 0.0, LIMIT))


@pytest.mark.parametrize(("rss", "code"), [(UNDER, 0), (OVER, 1)])
def test_gate_memory_verdict_controls_step_and_whole_gate_evidence(repo: Git, held: HeldMemory, rss: int, code: int) -> None:
    repo.write(".config/gate-inputs.toml", 'lint = ["app.py"]\n')
    env = {**os.environ, **repo.env, "GATE_VERBOSE": "", "GATE_RUNNER_BUSY": "0"}
    retry = Path(env["GATE_RUN_HISTORY"]).with_name("retry.json")
    env["BLUEPRINT_RELEASE_RETRY"] = str(retry)
    receipts = Receipts(repo.root / repo.git("rev-parse", "--git-common-dir") / "gate-receipts.json")
    files = inputs.files_of(repo.root, env)
    assert files is not None
    keys = inputs.step_keys(repo.root, ("lint",), files, env)
    receipts.record(inputs.receipt_name("lint"), keys["lint"])
    run_gate_cli(["start", "--repo", str(repo.root)], cwd=repo.root, env=env)

    def run_step(call: StepInvocation) -> tuple[int, bool]:
        call.log.write_text("finished", encoding="utf-8")
        held.changed(rss)
        retry.parent.mkdir(parents=True, exist_ok=True)
        retry.write_text("{}", encoding="utf-8")
        return 0, False

    done = run_gate_cli(
        ["steps", "--repo", str(repo.root), "--all", "lint"],
        cwd=repo.root,
        env=env,
        execution=Execution(step=run_step, memory=held.probe, watch=lambda _memory: None),
    )
    assert done.returncode == code
    run_gate_cli(["passed", "--repo", str(repo.root)], cwd=repo.root, env=env)
    assert receipts.remembers("gate-check") is (code == 0)
    assert receipts.has(inputs.receipt_name("lint"), keys["lint"]) is (code == 0)
    rows = [json.loads(line) for line in Path(env["GATE_RUN_HISTORY"]).read_text(encoding="utf-8").splitlines()]
    assert rows[-1]["peak_tree_rss_bytes"] == rss
    assert retry.exists() is (code == 0)
    if code:
        assert done.stderr.count("held 1200 bytes") == 1
        assert "gate ok" not in done.stderr
        assert rows[-1]["verdict"] != "pass"


@pytest.mark.parametrize(("rss", "code"), [(UNDER, 0), (OVER, 1)])
def test_standalone_test_memory_stop_withholds_even_explicit_suite_passes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, held: HeldMemory, rss: int, code: int
) -> None:
    retry = tmp_path / "retry.json"
    monkeypatch.setenv("BLUEPRINT_RELEASE_RETRY", str(retry))

    def runner(*_args: object, env: dict[str, str], **_kwargs: object) -> RunResult:
        assert isinstance(env, dict)
        Path(env["GATE_RUNNER_PASSED"]).write_text("suite\n", encoding="utf-8")
        Path(env["GATE_RUNNER_FAILURES"]).write_text('{"suite": ["suite::failed"]}', encoding="utf-8")
        held.changed(rss)
        retry.write_text("{}", encoding="utf-8")
        return RunResult(0, None)

    receipts_path = tmp_path / "receipts.json"
    result = main(
        ["test", "--cwd", str(tmp_path), "--receipts", str(receipts_path), "--", "fake-runner"],
        stdin=io.StringIO("suite\tkey\n"),
        execution=Execution(runner=runner, memory=held.probe, watch=lambda _memory: None),
    )
    assert result == code
    receipts = Receipts(receipts_path)
    assert receipts.has("suite", "key") is (code == 0)
    assert retry.exists() is (code == 0)
    if code:
        assert receipts.record("suite", "key") == ()


def test_serial_memory_fallback_records_only_the_completed_gate(repo: Git, held: HeldMemory) -> None:
    repo.write(".config/gate-inputs.toml", 'lint = ["app.py"]\ntest = ["app.py"]\n')
    env = {**os.environ, **repo.env, "GATE_VERBOSE": "", "GATE_RUNNER_BUSY": "0"}
    receipts = Receipts(repo.root / repo.git("rev-parse", "--git-common-dir") / "gate-receipts.json")
    files = inputs.files_of(repo.root, env)
    assert files is not None
    keys = inputs.step_keys(repo.root, ("lint", "test"), files, env)
    started = threading.Barrier(3)
    calls: list[str] = []

    def watch(memory: run_memory.RunMemory) -> None:
        if not memory.serial_fallback:
            started.wait(timeout=5)
            held.changed(OVER)
            memory.sample()

    def step(call: StepInvocation) -> tuple[int, bool]:
        calls.append(call.name)
        if "parallel-memory-stop" in call.env[run_memory.STOP_FILE]:
            started.wait(timeout=5)
            assert call.stop.wait(timeout=5)
            held.changed(UNDER)
        call.log.write_text("finished", encoding="utf-8")
        return (143, True) if call.stop.is_set() else (0, False)

    run_gate_cli(["start", "--repo", str(repo.root)], cwd=repo.root, env=env)
    done = run_gate_cli(
        ["steps", "--repo", str(repo.root), "--all", "lint", "test"],
        cwd=repo.root,
        env=env,
        execution=Execution(step=step, memory=held.probe, watch=watch),
    )
    assert done.returncode == 0
    assert calls[2:] == ["lint", "test"]
    assert done.stderr.count("one at a time") == 1
    run_gate_cli(["passed", "--repo", str(repo.root)], cwd=repo.root, env=env)
    assert receipts.remembers("gate-check")
    assert all(receipts.has(inputs.receipt_name(name), keys[name]) for name in ("lint", "test"))
    rows = [json.loads(line) for line in Path(env["GATE_RUN_HISTORY"]).read_text(encoding="utf-8").splitlines()]
    assert rows[-1]["peak_tree_rss_bytes"] == OVER
    assert rows[-1]["memory_serial_fallback"] is True
    assert rows[-1]["verdict"] == "pass"
