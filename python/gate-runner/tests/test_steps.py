from __future__ import annotations

import json
import os
import re
import signal
import subprocess
import sys
import textwrap
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
from gate_runner.errors import StoppedError
from gate_runner.execution import Execution
from gate_runner.notice import scrub
from gate_runner.plan import Resources
from gate_runner.steps import INTERNAL, _run_threads, run_steps

from .cli_support import run_gate_cli

if TYPE_CHECKING:
    from collections.abc import Generator

    from gate_runner.step_process import StepInvocation

FAKE = textwrap.dedent(
    """\
    #!/bin/sh
    case "$1" in
      ok) echo "ok output" ;;
      one) touch "$MEET/a"; n=0; while [ ! -e "$MEET/b" ] && [ $n -lt 300 ]; do sleep 0.1; n=$((n+1)); done; [ -e "$MEET/b" ] && echo one ;;
      two) touch "$MEET/b"; n=0; while [ ! -e "$MEET/a" ] && [ $n -lt 300 ]; do sleep 0.1; n=$((n+1)); done; [ -e "$MEET/a" ] && echo two ;;
      slow) sleep 2; echo slow output ;;
      hang) sleep 60 ;;
      pidhang) echo $$ > "$MEET/pid"; sleep 60 ;;
      x125) echo "docker said no"; exit 125 ;;
      fail) echo "boom: the reason"; exit 3 ;;
      skip) echo "skipped lint: no file changed" ;;
      wait) [ -n "$GATE_NOTICE_FD" ] && echo "gate-lock: waiting for a slot" >&"$GATE_NOTICE_FD"; echo "quiet log line" ;;
      env) echo "fd=$GATE_NOTICE_FD id=$GATE_NOTICE_ID step=$GATE_STEP"; exit 3 ;;
    esac
    """
)


@pytest.fixture
def fake(tmp_path: Path) -> str:
    path = tmp_path / "fake-just"
    path.write_text(FAKE)
    path.chmod(0o755)
    return str(path)


def _steps(fake: str, *names: str, flags: tuple[str, ...] = (), **env: str) -> subprocess.CompletedProcess[str]:
    cmd = ["steps", "--runner", fake, *flags, *names]
    return run_gate_cli(cmd, cwd=Path.cwd(), env={**os.environ, **env})


def _notice_steps(fake: str, *names: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "gate_runner", "steps", "--runner", fake, *names], capture_output=True, text=True, check=False
    )


def test_every_step_passing_makes_a_pass_and_one_timing_line(fake: str) -> None:
    done = _steps(fake, "ok", "skip")
    assert done.returncode == 0
    assert re.search(r"^gate base=\S+ files=\S+: ok skip$", done.stderr, re.MULTILINE)
    assert re.search(r"^ok   ok \d+s \| declares no inputs$", done.stderr, re.MULTILINE)
    assert re.search(r"^gate ok \| 1 ok 1 skipped \| \d+s$", done.stderr, re.MULTILINE)


def test_the_steps_run_at_once(fake: str, tmp_path: Path) -> None:
    done = _steps(fake, "one", "two", MEET=str(tmp_path))
    assert done.returncode == 0


@pytest.mark.parametrize(("cpus", "ram", "limit"), [(2, 16.0, 2), (8, 0.5, 1), (32, 16.0, 8)])
def test_checks_are_bounded_by_pool_sizing_while_tests_can_start(cpus: int, ram: float, limit: int) -> None:
    ready = threading.Condition()
    release = threading.Event()
    started: set[str] = set()
    running: set[str] = set()
    completed: set[str] = set()
    names = [*(f"check-{index}" for index in range(12)), "test"]

    def began(name: str) -> None:
        with ready:
            started.add(name)
            ready.notify_all()

    def step(call: StepInvocation) -> tuple[int, bool]:
        try:
            if call.name == "test":
                with ready:
                    assert ready.wait_for(lambda: len(started) == len(names) and len(running) >= limit, timeout=5)
                    assert len(running) == limit
                release.set()
            else:
                with ready:
                    running.add(call.name)
                    ready.notify_all()
                assert release.wait(5)
            call.log.write_text("finished")
            with ready:
                completed.add(call.name)
            return 0, False
        finally:
            if call.name == "test":
                release.set()

    execution = Execution(step=step, resources=lambda: Resources(cpus, ram))
    report = run_steps(names, env={}, started=began, test_steps=("test",), execution=execution)
    assert not report.failed
    assert not report.not_judged
    assert completed == set(names)


def test_each_steps_run_gives_its_children_one_temporary_plan_cache(tmp_path: Path) -> None:
    runner = tmp_path / "runner"
    runner.write_text('#!/bin/sh\nprintf "%s" "$GATE_RUN_CACHE"\n')
    runner.chmod(0o755)
    first = run_steps(["one", "two"], runner=str(runner), env={})
    second = run_steps(["one"], runner=str(runner), env={})
    locations = [step.log for step in first.steps]
    assert locations[0]
    assert locations[0] == locations[1]
    assert second.steps[0].log != locations[0]
    assert not Path(locations[0]).exists()


@pytest.mark.parametrize("failed", [(), ("lint",), ("types",), ("lint", "types")])
def test_tests_run_beside_checks_and_are_cancelled_by_static_failures(tmp_path: Path, failed: tuple[str, ...]) -> None:
    for name in ("lint", "types"):
        os.mkfifo(tmp_path / name)
        os.mkfifo(tmp_path / f"{name}-done")
    os.mkfifo(tmp_path / "checks-ready")
    runner = tmp_path / "runner"
    runner.write_text(
        f"#!{sys.executable}\n"
        "import pathlib, signal, sys\n"
        f"failed = {failed!r}\n"
        "name = sys.argv[1]\n"
        "if name == 'test':\n"
        "    for check in ('lint', 'types'):\n"
        "        pathlib.Path(check).write_text('running')\n"
        "    if failed:\n"
        "        signal.pause()\n"
        "    else:\n"
        "        for check in ('lint', 'types'):\n"
        "            assert pathlib.Path(check + '-done').read_text() == 'finished'\n"
        "else:\n"
        "    assert pathlib.Path(name).read_text() == 'running'\n"
        "    if name == 'lint':\n"
        "        pathlib.Path('checks-ready').write_text('ready')\n"
        "    else:\n"
        "        assert pathlib.Path('checks-ready').read_text() == 'ready'\n"
        "    if not failed:\n"
        "        pathlib.Path(name + '-done').write_text('finished')\n"
        "print('output', flush=True)\n"
        "sys.exit(int(name in failed))\n"
    )
    runner.chmod(0o755)
    report = run_steps(
        ["test", "lint", "types"],
        runner=str(runner),
        cwd=tmp_path,
        env={},
        step_limit=5,
        test_steps=("test",),
        static_steps=("lint", "types"),
    )
    assert tuple(step.name for step in report.failed) == failed
    test = report.steps[0]
    if failed:
        assert test.stopped
        assert "not run" in test.log
        assert all(name in test.log for name in failed)
    else:
        assert test.returncode == 0


def test_queued_tests_never_start_after_a_static_failure(tmp_path: Path) -> None:
    queued = tmp_path / "queued"
    os.mkfifo(queued)
    runner = tmp_path / "runner"
    runner.write_text(
        f"#!{sys.executable}\n"
        "import pathlib, sys\n"
        "with pathlib.Path('launched').open('a') as log:\n"
        "    log.write(sys.argv[1] + '\\n')\n"
        "assert pathlib.Path('queued').read_text() == 'queued'\n"
        "print('bad types')\n"
        "sys.exit(1)\n"
    )
    runner.chmod(0o755)

    @contextmanager
    def slot(_name: str, stop: threading.Event) -> Generator[dict[str, str]]:
        queued.write_text("queued")
        if stop.wait(5):
            raise StoppedError
        yield {}

    report = run_steps(
        ["test", "types"],
        runner=str(runner),
        cwd=tmp_path,
        env={},
        step_limit=5,
        test_steps=("test",),
        static_steps=("types",),
        heavy=("test",),
        slot=slot,
    )
    assert (tmp_path / "launched").read_text().splitlines() == ["types"]
    assert report.steps[0].stopped
    assert "not run test" in report.steps[0].log
    assert "types" in report.steps[0].log


def test_static_cancellation_is_reported_in_the_compact_gate(fake: str, tmp_path: Path) -> None:
    done = _steps(fake, "hang", "fail", flags=("--test-step", "hang", "--static-step", "fail"), GATE_VERBOSE="")
    assert done.returncode == 1
    assert "not run hang: cancelled after static failures: fail" in done.stderr
    summary = json.loads((tmp_path / "gate-logs" / "summary.json").read_text())
    assert summary["steps"]["hang"]["status"] == "stop"
    assert "static failures: fail" in summary["steps"]["hang"]["why"]


def test_a_failing_step_fails_the_gate_and_prints_its_log_and_marks_it(fake: str) -> None:
    done = _steps(fake, "ok", "fail")
    assert done.returncode == 1
    assert re.search(r"--- fail ✗ \d+s\nboom: the reason\nlog: \S+gate-logs/[\w-]+/fail\.log", done.stderr)
    assert re.search(r"^FAIL fail \d+s", done.stderr, re.MULTILINE)
    assert "gate FAIL fail |" in done.stderr
    assert "ok output" not in done.stderr


def test_a_step_over_its_budget_is_marked_and_a_slow_gate_is_warned_about(fake: str) -> None:
    done = _steps(fake, "slow", "ok", GATE_STEP_BUDGET="1", GATE_BUDGET="1")
    assert done.returncode == 0
    assert re.search(r"slow \d+s ⚠ over 1s", done.stderr)
    assert "ok 0s ⚠" not in done.stderr
    assert re.search(r"gate: ⚠ \d+s is over the 1s gate budget", done.stderr)


def test_the_budgets_default_to_60_and_180_seconds(fake: str) -> None:
    done = _steps(fake, "ok")
    assert "⚠" not in done.stderr


def test_a_skipped_line_is_repeated_on_the_terminal(fake: str) -> None:
    done = _steps(fake, "skip", "ok")
    assert "skipped lint: no file changed" in done.stderr


def test_a_notice_reaches_the_terminal_and_stays_out_of_the_log(fake: str) -> None:
    done = _notice_steps(fake, "wait", "fail")
    assert "gate-lock: waiting for a slot" in done.stderr
    assert "quiet log line" not in done.stderr


def test_a_step_is_told_where_the_terminal_is(fake: str) -> None:
    done = _notice_steps(fake, "wait")
    assert done.returncode == 0
    assert "waiting for a slot" in done.stderr


def test_the_runner_defaults_to_just_and_a_missing_one_is_an_error() -> None:
    done = subprocess.run(
        [sys.executable, "-m", "gate_runner", "steps", "--runner", "/nonexistent/just", "ok"], capture_output=True, text=True, check=False
    )
    assert done.returncode == 1
    assert "gate FAIL ok" in done.stderr


def test_no_step_names_is_a_usage_error(fake: str) -> None:
    done = _steps(fake)
    assert done.returncode == 2


def test_a_failure_is_shown_while_the_other_steps_are_still_running(fake: str) -> None:
    cmd = [sys.executable, "-m", "gate_runner", "steps", "--runner", fake, "slow", "fail"]
    with subprocess.Popen(cmd, stderr=subprocess.PIPE, text=True) as proc:
        assert proc.stderr is not None
        seen = []
        for line in proc.stderr:
            seen.append(line)
            if line.startswith("--- fail"):
                assert proc.poll() is None
                break
        rest = proc.stderr.read()
        assert proc.wait() == 1
    assert "boom: the reason" in rest
    assert "gate FAIL fail" in rest


def test_a_step_over_its_limit_has_its_whole_tree_stopped_and_is_named(fake: str) -> None:
    done = _steps(fake, "hang", "ok", flags=("--step-limit", "1"))
    assert done.returncode == 1
    assert "hang" in done.stderr
    assert "ran over its 1s limit" in done.stderr
    assert re.search(r"^FAIL hang \d+s", done.stderr, re.MULTILINE)


def test_fail_fast_stops_the_others_and_never_calls_them_passed(fake: str) -> None:
    done = _steps(fake, "hang", "fail", flags=("--fail-fast",))
    assert done.returncode == 1
    assert re.search(r"^stop hang \d+s", done.stderr, re.MULTILINE)
    assert "gate FAIL fail" in done.stderr
    assert "not judged" in done.stderr
    assert "gate FAIL fail hang" not in done.stderr


def test_the_release_gate_refuses_fail_fast(fake: str) -> None:
    done = _steps(fake, "ok", flags=("--fail-fast", "--all"))
    assert done.returncode == 2


def test_fail_fast_is_reachable_through_the_environment(fake: str) -> None:
    done = _steps(fake, "hang", "fail", GATE_FAIL_FAST="1")
    assert re.search(r"^stop hang \d+s", done.stderr, re.MULTILINE)


def test_a_recipe_that_itself_exits_125_is_a_failure_not_a_stop(fake: str) -> None:
    done = _steps(fake, "x125", "ok")
    assert done.returncode == 1
    assert "gate FAIL x125" in done.stderr
    assert "not judged" not in done.stderr


def test_a_step_the_gate_could_not_run_fails_and_the_report_survives() -> None:
    def boom(*_args: object, **_kwargs: object) -> tuple[int, bool]:
        message = "disk full"
        raise RuntimeError(message)

    report = run_steps(["a", "b"], env={}, execution=Execution(step=boom))
    assert [step.returncode for step in report.steps] == [INTERNAL, INTERNAL]
    assert "disk full" in report.steps[0].log
    assert len(report.failed) == 2


def test_sigterm_stops_every_steps_tree(fake: str, tmp_path: Path) -> None:
    fifo = tmp_path / "pid"
    os.mkfifo(fifo)
    cmd = [sys.executable, "-m", "gate_runner", "steps", "--runner", fake, "pidhang"]
    proc = subprocess.Popen(cmd, stderr=subprocess.PIPE, env={**os.environ, "MEET": str(tmp_path)})
    with fifo.open() as started:
        pid = int(started.read())
    proc.send_signal(signal.SIGTERM)
    proc.communicate(timeout=30)
    with pytest.raises(ProcessLookupError):
        os.kill(pid, 0)


def test_a_failed_thread_start_stops_the_started_steps_and_does_not_hang(monkeypatch: pytest.MonkeyPatch) -> None:
    started = threading.Event()
    release = threading.Event()
    calls = 0
    real = threading.Thread.start

    def start(self: threading.Thread) -> None:
        nonlocal calls
        calls += 1
        if calls == 2:
            message = "can't start new thread"
            raise RuntimeError(message)
        real(self)

    monkeypatch.setattr(threading.Thread, "start", start)

    def one(_name: str) -> None:
        started.set()
        release.wait(10)

    stopper = threading.Event()
    threading.Thread(target=lambda: (stopper.wait(10), release.set()), daemon=True).start()
    with pytest.raises(RuntimeError):
        _run_threads(["a", "b"], one, stopper)
    assert stopper.is_set()


def test_a_false_value_leaves_fail_fast_off(fake: str) -> None:
    done = _steps(fake, "slow", "fail", GATE_FAIL_FAST="0")
    assert "not judged" not in done.stderr


def test_a_step_named_twice_is_refused(fake: str) -> None:
    assert _steps(fake, "ok", "ok").returncode == 2


def test_every_step_says_in_one_line_why_it_runs(fake: str) -> None:
    done = _steps(fake, "ok", "skip")
    assert "ok   ok 0s | declares no inputs\n" in done.stderr
    assert "skipped lint: no file changed\n" in done.stderr


def test_a_label_tags_every_line_that_names_a_step_and_changes_no_log_file(fake: str) -> None:
    done = _steps(
        fake, "ok", "fail", "skip", flags=("--label", "ok=backend:ok", "--label", "fail=frontend:fail", "--label", "skip=backend:skip")
    )
    assert done.returncode == 1
    assert re.search(r"^gate base=\S+ files=\S+: backend:ok frontend:fail backend:skip$", done.stderr, re.MULTILINE)
    assert re.search(r"^ok   backend:ok \d+s", done.stderr, re.MULTILINE)
    assert re.search(r"^FAIL frontend:fail \d+s", done.stderr, re.MULTILINE)
    assert re.search(r"--- frontend:fail ✗ \d+s\nboom: the reason\nlog: \S+gate-logs/[\w-]+/fail\.log", done.stderr)
    assert "skipped backend:skip: skipped lint: no file changed" not in done.stderr
    assert "skipped backend:skip: lint: no file changed" in done.stderr
    assert "gate FAIL frontend:fail |" in done.stderr


def test_a_step_with_no_label_keeps_its_name(fake: str) -> None:
    done = _steps(fake, "ok", "fail", flags=("--label", "fail=frontend:fail"))
    assert re.search(r"^ok   ok \d+s", done.stderr, re.MULTILINE)
    assert re.search(r"^FAIL frontend:fail \d+s", done.stderr, re.MULTILINE)


def test_a_label_is_one_step_equals_one_label() -> None:
    done = subprocess.run(
        [sys.executable, "-m", "gate_runner", "steps", "--label", "nonsense", "ok"], capture_output=True, text=True, check=False
    )
    assert done.returncode == 2


def test_a_step_is_told_its_gates_descriptor_and_its_identity_whatever_the_outer_environment_said(fake: str) -> None:
    done = _steps(fake, "env", GATE_NOTICE_FD="99", GATE_NOTICE_ID="1:2", GATE_STEP="outer")
    told = re.search(r"fd=(\d+) id=(\d+:\d+)", done.stderr)
    assert told is not None, done.stderr
    assert told.group(1) != "99"
    assert told.group(2) != "1:2"
    assert "step=env" in done.stderr


def test_a_step_s_plan_cache_never_reaches_the_runner_of_a_test_suite() -> None:
    assert scrub({"GATE_RUN_CACHE": "/plans", "KEPT": "1"}) == {"KEPT": "1"}
