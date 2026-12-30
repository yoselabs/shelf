from __future__ import annotations

import io
import json
import os
from pathlib import Path
from typing import Protocol

import pytest
from gate_runner import inputs, run_memory, steps
from gate_runner.cli import main
from gate_runner.receipts import Receipts
from gate_runner.runner import RunResult
from stream_proc.procfs import Proc

from . import run_gate_cli


class Git(Protocol):
    root: Path
    env: dict[str, str]

    def git(self, *args: str) -> str: ...

    def write(self, rel: str, text: str) -> None: ...


LIMIT = 1000
UNDER = 500
OVER = 1200


@pytest.fixture
def held(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    memory = [UNDER]

    def read() -> dict[int, Proc]:
        row = Proc(os.getpid(), 1, 1, 1, "start", "R", cmd="gate", rss=memory[0])
        return {row.pid: row}

    monkeypatch.setattr(run_memory, "probe", lambda: run_memory.MemoryProbe(read, lambda: 0.0, LIMIT))
    monkeypatch.setattr(run_memory.RunMemory, "_watch", lambda self: None)
    return memory


@pytest.mark.parametrize(("rss", "code"), [(UNDER, 0), (OVER, 1)])
def test_gate_memory_verdict_controls_step_and_whole_gate_evidence(
    repo: Git, monkeypatch: pytest.MonkeyPatch, held: list[int], rss: int, code: int
) -> None:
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

    def run_step(name: str, log: Path, **_kwargs: object) -> tuple[int, bool]:
        log.write_text("finished", encoding="utf-8")
        held[0] = rss
        retry.parent.mkdir(parents=True, exist_ok=True)
        retry.write_text("{}", encoding="utf-8")
        return 0, False

    monkeypatch.setattr(steps, "_run_step", run_step)
    done = run_gate_cli(["steps", "--repo", str(repo.root), "--all", "lint"], cwd=repo.root, env=env)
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
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, held: list[int], rss: int, code: int
) -> None:
    retry = tmp_path / "retry.json"
    monkeypatch.setenv("BLUEPRINT_RELEASE_RETRY", str(retry))

    def runner(*_args: object, **kwargs: object) -> RunResult:
        env = kwargs["env"]
        assert isinstance(env, dict)
        Path(env["GATE_RUNNER_PASSED"]).write_text("suite\n", encoding="utf-8")
        Path(env["GATE_RUNNER_FAILURES"]).write_text('{"suite": ["suite::failed"]}', encoding="utf-8")
        held[0] = rss
        retry.write_text("{}", encoding="utf-8")
        return RunResult(0, None)

    monkeypatch.setattr("gate_runner.slot_session.run_runner", runner)
    receipts_path = tmp_path / "receipts.json"
    result = main(
        ["test", "--cwd", str(tmp_path), "--receipts", str(receipts_path), "--", "fake-runner"],
        stdin=io.StringIO("suite\tkey\n"),
    )
    assert result == code
    receipts = Receipts(receipts_path)
    assert receipts.has("suite", "key") is (code == 0)
    assert retry.exists() is (code == 0)
    if code:
        assert receipts.record("suite", "key") == ()
