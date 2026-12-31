from __future__ import annotations

import json
import signal
import subprocess
from pathlib import Path
from typing import TYPE_CHECKING, Literal
from unittest.mock import Mock

import pytest
from gate_runner.cpu_activity import CpuActivity
from gate_runner.machine_load import QuietMachine
from gate_runner_python.stages import run_tests
from stream_proc import Result

if TYPE_CHECKING:
    from collections.abc import Callable


def _cut_off_stage(cmd: list[str], **_kwargs: object) -> Result:
    options = dict(word.split("=", 1) for word in cmd if word.startswith("--gate-") and "=" in word)
    nodeid = "test_subject.py::test_cut_off"
    Path(options["--gate-runner-lanes"]).write_text(
        json.dumps({"lanes": [], "deferred": [], "remaining": [nodeid], "selected": [nodeid]}),
        encoding="utf-8",
    )
    Path(options["--gate-budget-results"] + ".active").write_text(
        json.dumps({"active": [nodeid], "finished": [], "failed": {}, "pending": []}),
        encoding="utf-8",
    )
    return Result(None, None, "wall", 0, 0, None, 0.0)


@pytest.mark.parametrize(
    ("loaded", "kind", "expected"),
    [
        (True, "pass", "pass"),
        (True, "assertion", "fail"),
        (True, "timeout", "unfinished"),
        (True, "killed", "unfinished"),
        (True, "cpu", "cpu"),
        (True, "ceiling", "fail"),
        (True, "quiet_cpu", "fail"),
        (False, "pass", "fail"),
    ],
)
def test_cut_off_stages_recover_only_active_tests_without_failure_shortcuts(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    *,
    loaded: bool,
    kind: str,
    expected: str,
) -> None:
    nodeid = "test_subject.py::test_cut_off"
    (tmp_path / "test_subject.py").write_text("def test_cut_off():\n    pass\n", encoding="utf-8")
    machine = QuietMachine(
        lambda: loaded,
        lambda _seconds: None,
        iter([0.0, float("inf")]).__next__,
        read=iter([CpuActivity(0, 0, 0, 4), CpuActivity(40 if loaded and kind != "quiet_cpu" else 0, 10, 0, 4)]).__next__,
    )

    def execute(cmd: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
        assert cmd[-1] == nodeid
        assert "--gate-budget-rerun" in cmd
        if kind == "timeout":
            raise subprocess.TimeoutExpired(cmd, 0)
        if kind == "killed":
            return subprocess.CompletedProcess(cmd, -signal.SIGKILL, "", "")
        results = Path(next(word.split("=", 1)[1] for word in cmd if word.startswith("--gate-budget-results=")))
        cpu = kind in {"cpu", "ceiling", "quiet_cpu"}
        failed = kind == "assertion" or cpu
        results.write_text(
            json.dumps(
                {
                    "failures": {nodeid: kind} if failed else {},
                    "budget": [nodeid] if cpu else [],
                    "ran": [] if failed else [nodeid],
                    "cpu": {nodeid: [21 if kind == "ceiling" else 15, 10]},
                }
            ),
            encoding="utf-8",
        )
        return subprocess.CompletedProcess(cmd, int(failed), "", "")

    executor = Mock(side_effect=execute)
    retry = tmp_path / "retry.json"
    notes = tmp_path / "unjudged"
    outcome = run_tests(
        ["test_subject.py"],
        cwd=tmp_path,
        command=["pytest"],
        env={"BLUEPRINT_RELEASE_RETRY": str(retry), "GATE_RUNNER_UNJUDGED": str(notes)},
        execute=_cut_off_stage,
        machine=machine,
        rerun=executor,
    )
    assert executor.call_count == int(loaded)
    assert outcome.ok is (expected in {"pass", "cpu"})
    assert outcome.passed == (("test_subject.py",) if expected == "pass" else ())
    assert outcome.failed == ((nodeid,) if loaded and expected == "fail" else ())
    assert outcome.not_judged == ((nodeid,) if expected in {"unfinished", "cpu"} else ())
    assert outcome.recovered == ((nodeid,) if loaded else ())
    assert json.loads(retry.read_text(encoding="utf-8")) == ({"test_subject.py": [nodeid]} if loaded and expected == "fail" else {})
    if expected == "cpu":
        assert f"{nodeid}: not judged: machine overloaded; 15.0s of CPU against 10s" in notes.read_text()
    if kind == "ceiling":
        assert "over twice the limit" in capsys.readouterr().err


def _cut_off_with(
    checkpoint: dict[str, object],
    *,
    written: dict[str, object] | None = None,
    stopped: Literal["wall", "rss"] = "wall",
    nodeid: str = "test_subject.py::test_cut_off",
) -> Callable[..., Result]:
    def stage(cmd: list[str], **_kwargs: object) -> Result:
        options = dict(word.split("=", 1) for word in cmd if word.startswith("--gate-") and "=" in word)
        Path(options["--gate-runner-lanes"]).write_text(
            json.dumps({"lanes": [], "deferred": [], "remaining": [nodeid], "selected": [nodeid]}), encoding="utf-8"
        )
        base: dict[str, object] = {"active": [nodeid], "finished": [], "failed": {}, "pending": []}
        Path(options["--gate-budget-results"] + ".active").write_text(json.dumps({**base, **checkpoint}), encoding="utf-8")
        if written is not None:
            Path(options["--gate-runner-outcomes"]).write_text(json.dumps(written), encoding="utf-8")
        return Result(None, None, stopped, 0, 0, None, 0.0)

    return stage


@pytest.mark.parametrize("case", ["collection error", "outcomes written", "memory limit", "unlocatable failure"])
def test_an_unsound_cut_off_checkpoint_never_recovers_into_a_pass(tmp_path: Path, case: str) -> None:
    (tmp_path / "test_subject.py").write_text("def test_cut_off():\n    pass\n", encoding="utf-8")
    machine = QuietMachine(
        lambda: True,
        lambda _seconds: None,
        iter([0.0, float("inf")]).__next__,
        read=iter([CpuActivity(0, 0, 0, 4), CpuActivity(40, 10, 0, 4)]).__next__,
    )
    checkpoint: dict[str, object] = {"collect_failed": ["test_broken.py"]} if case == "collection error" else {}
    written: dict[str, object] | None = {"clean": True, "closed": False} if case == "outcomes written" else None
    node = "gone.py::test_cut_off" if case == "unlocatable failure" else "test_subject.py::test_cut_off"
    cut = _cut_off_with(checkpoint, written=written, stopped="rss" if case == "memory limit" else "wall", nodeid=node)

    def execute(cmd: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
        results = Path(next(word.split("=", 1)[1] for word in cmd if word.startswith("--gate-budget-results=")))
        failing = case == "unlocatable failure"
        results.write_text(
            json.dumps({"failures": {cmd[-1]: "boom"} if failing else {}, "budget": [], "ran": [] if failing else [cmd[-1]]}),
            encoding="utf-8",
        )
        return subprocess.CompletedProcess(cmd, int(failing), "", "")

    outcome = run_tests(["test_subject.py"], cwd=tmp_path, command=["pytest"], env={}, execute=cut, machine=machine, rerun=execute)
    assert not outcome.ok
    assert outcome.passed == ()


def test_a_zero_exit_stage_that_left_selected_tests_unfinished_is_untrusted(tmp_path: Path) -> None:
    (tmp_path / "test_subject.py").write_text("def test_cut_off():\n    pass\n", encoding="utf-8")

    def stage(cmd: list[str], **_kwargs: object) -> Result:
        options = dict(word.split("=", 1) for word in cmd if word.startswith("--gate-") and "=" in word)
        Path(options["--gate-runner-lanes"]).write_text(
            json.dumps({"lanes": [], "deferred": [], "remaining": ["test_subject.py::test_cut_off"]}), encoding="utf-8"
        )
        Path(options["--gate-runner-outcomes"]).write_text(
            json.dumps({"clean": True, "complete": False, "closed": True, "maxfail": False, "selected": 1, "bad": [], "failed": []}),
            encoding="utf-8",
        )
        return Result(0, None, None, 0, 0, None, 0.0)

    outcome = run_tests(["test_subject.py"], cwd=tmp_path, command=["pytest"], env={}, execute=stage)
    assert not outcome.ok
    assert outcome.untrusted == ("parallel",)
