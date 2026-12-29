from __future__ import annotations

import io
import json
import os
import select
import shlex
import signal
import subprocess
import sys
import textwrap
import threading
import time
from typing import TYPE_CHECKING

import pytest
from any_lease import Leases
from gate_runner import notice as descriptors
from gate_runner.cli import REPEAT_WAIT_NOTICE, main
from gate_runner.cli import notice as cli_notice
from gate_runner.receipts import Receipts
from gate_runner.runner import RUNNER_STALL_S
from gate_runner.state import GateState

if TYPE_CHECKING:
    from pathlib import Path

RUNNER = textwrap.dedent(
    """
    import sys, time
    units = sys.argv[1:]
    open("ran.log", "a").write(" ".join(units) + "\\n")
    if any(u.startswith("hang") for u in units):
        time.sleep(30)
    for u in units:
        if u.startswith("chatty"):
            print("output from the runner")
    sys.exit(1 if any(u.startswith("bad") for u in units) else 0)
    """
)


@pytest.fixture
def root(tmp_path: Path) -> Path:
    (tmp_path / "runner.py").write_text(RUNNER)
    return tmp_path


def _go(root: Path, plan: str, *args: str, capsys: pytest.CaptureFixture[str]) -> tuple[int, str, str]:
    code = main(
        [
            "test",
            "--receipts",
            str(root / "receipts.json"),
            "--lease-root",
            str(root / "leases"),
            "--cwd",
            str(root),
            *args,
            "--",
            sys.executable,
            "runner.py",
        ],
        stdin=io.StringIO(plan),
    )
    out = capsys.readouterr()
    return code, out.out, out.err


def _ran(root: Path) -> list[str]:
    log = root / "ran.log"
    return log.read_text().splitlines() if log.exists() else []


@pytest.mark.parametrize("cached", [(), ("main",), ("main", "slow")])
def test_two_passes_share_one_slot_and_cached_passes_take_none(root: Path, cached: tuple[str, ...]) -> None:
    (root / "runner.py").write_text(
        "import os\nfrom pathlib import Path\nfrom any_lease import Leases, OwnLimit\n"
        'held = Leases(Path(os.environ["GATE_LEASE_ROOT"])).holders("tests", OwnLimit(2))\n'
        "assert len(held) == 1 and held[0].holder is not None\n"
        'Path("slots.log").open("a").write(str(held[0].holder.created) + "\\n")\n' + RUNNER
    )
    passes = []
    for name in ("main", "slow"):
        receipts = root / f"{name}.json"
        if name in cached:
            Receipts(receipts).record(name, "key")
        passes.append(
            {
                "argv": [
                    "test",
                    "--receipts",
                    str(receipts),
                    "--lease-root",
                    str(root / "leases"),
                    "--cwd",
                    str(root),
                    "--",
                    sys.executable,
                    "runner.py",
                ],
                "plan": f"{name}\tkey\n",
            }
        )
    assert main(["test-series"], stdin=io.StringIO(json.dumps(passes))) == 0
    slots = root / "slots.log"
    assert (set(slots.read_text().splitlines()) if slots.exists() else set()) == (
        set() if len(cached) == 2 else {slots.read_text().splitlines()[0]}
    )
    assert not Leases(root / "leases").holders("tests", 1)
    assert _ran(root) == [name for name in ("main", "slow") if name not in cached]
    assert all(Receipts(root / f"{name}.json").has(name, "key") for name in ("main", "slow"))


def test_a_series_stops_after_a_failed_pass_and_keeps_the_slot_until_the_runner_exits(root: Path) -> None:
    passes = [
        {
            "argv": [
                "test",
                "--receipts",
                str(root / "r.json"),
                "--lease-root",
                str(root / "leases"),
                "--cwd",
                str(root),
                "--",
                sys.executable,
                "runner.py",
            ],
            "plan": f"{name}\tkey\n",
        }
        for name in ("bad", "slow")
    ]
    assert main(["test-series"], stdin=io.StringIO(json.dumps(passes))) == 1
    assert _ran(root) == ["bad"]
    assert not Leases(root / "leases").holders("tests", 1)


def test_a_unit_runs_and_its_green_result_is_not_run_again_under_the_same_key(root: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert _go(root, "a\tk1\n", capsys=capsys)[0] == 0
    assert _ran(root) == ["a"]
    code, _out, err = _go(root, "a\tk1\n", capsys=capsys)
    assert (code, _ran(root)) == (0, ["a"])
    assert "1 suite(s) skipped" in err


def test_a_changed_key_runs_the_unit_again(root: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _go(root, "a\tk1\n", capsys=capsys)
    _go(root, "a\tk2\n", capsys=capsys)
    assert _ran(root) == ["a", "a"]


def test_a_unit_with_no_key_always_runs(root: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _go(root, "a\t\n", capsys=capsys)
    _go(root, "a\n", capsys=capsys)
    assert _ran(root) == ["a", "a"]


def test_the_units_left_reach_the_runner_together_and_in_plan_order(root: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _go(root, "b\tk\n", capsys=capsys)
    _go(root, "a\tk\nb\tk\nc\tk\n", capsys=capsys)
    assert _ran(root) == ["b", "a c"]


def test_a_red_run_exits_1_and_records_nothing(root: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert _go(root, "bad\tk1\n", capsys=capsys)[0] == 1
    assert not (root / "receipts.json").exists()
    assert _go(root, "bad\tk1\n", capsys=capsys)[0] == 1


def test_nothing_to_run_is_a_pass_that_starts_no_runner(root: Path, capsys: pytest.CaptureFixture[str]) -> None:
    code, _out, err = _go(root, "", capsys=capsys)
    assert (code, _ran(root)) == (0, [])
    assert "nothing to run" in err


def test_the_notice_descriptor_does_not_reach_the_runners_tree(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (root / "probe.py").write_text(
        'import os\nopen("seen.log", "w").write(os.environ.get("GATE_NOTICE_FD", "absent") + os.environ.get("GATE_NOTICE_ID", "absent"))\n'
    )
    read, write = os.pipe()
    try:
        monkeypatch.setenv("GATE_NOTICE_FD", str(write))
        monkeypatch.setenv("GATE_NOTICE_ID", "1:2")
        args = ["test", "--receipts", str(root / "r.json"), "--lease-root", str(root / "leases"), "--cwd", str(root)]
        code = main([*args, "--", sys.executable, "probe.py"], stdin=io.StringIO("a\tk\n"))
    finally:
        os.close(read)
        os.close(write)
    assert (code, (root / "seen.log").read_text()) == (0, "absentabsent")


def test_the_runners_output_reaches_the_caller(root: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert "output from the runner" in _go(root, "chatty\t\n", capsys=capsys)[1]


@pytest.mark.parametrize("background", ["0", "1"])
def test_a_runner_that_outlives_the_wall_limit_is_stopped_and_named(
    root: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch, background: str
) -> None:
    monkeypatch.setenv("GATE_BACKGROUND", background)
    retry = root / "retry.json"
    retry.write_text('{"hang": ["test_hang.py::test_hang"]}')
    monkeypatch.setenv("BLUEPRINT_RELEASE_RETRY", str(retry))
    code, _out, err = _go(root, "hang\tk\n", "--wall", "1", capsys=capsys)
    assert code == 1
    assert "wall limit" in err
    assert not (root / "receipts.json").exists()
    assert not retry.exists()


def test_a_runner_that_goes_silent_is_stopped_by_the_idle_limit(root: Path, capsys: pytest.CaptureFixture[str]) -> None:
    code, _out, err = _go(root, "hang\tk\n", "--idle", "1", capsys=capsys)
    assert code == 1
    assert "idle limit" in err


def test_a_stalled_runner_records_no_pass_and_releases_its_slot(root: Path, capsys: pytest.CaptureFixture[str]) -> None:
    code, out, err = _go(root, "hang\tk\n", "--stall", "0.2", capsys=capsys)
    assert code == 1
    assert "no output and no CPU for 0.2 s; process tree stopped" in out + err
    assert not (root / "receipts.json").exists()
    assert not Leases(root / "leases").holders("tests", 1)


def test_a_lease_waiter_speaks_well_inside_the_stall_window() -> None:
    assert 2 * REPEAT_WAIT_NOTICE < RUNNER_STALL_S


def test_no_runner_is_a_usage_error(root: Path, capsys: pytest.CaptureFixture[str]) -> None:
    code = main(["test", "--receipts", str(root / "r.json"), "--cwd", str(root)], stdin=io.StringIO("a\tk\n"))
    assert code == 2
    assert "give the runner" in capsys.readouterr().err


def test_a_run_waits_for_a_free_slot_and_says_who_holds_it(
    root: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("GATE_DETAIL_DIR", str(root))
    held = Leases(root / "leases").acquire("tests", 1, label="another gate")
    threading.Timer(1.0, held.release).start()
    began = time.monotonic()
    code, _out, err = _go(root, "a\t\n", "--slots", "1", capsys=capsys)
    assert code == 0
    assert time.monotonic() - began >= 0.9
    assert "waiting for a test slot" in err
    assert "another gate" in err
    metrics = json.loads((root / "test.metrics.json").read_text())
    assert metrics["wait_seconds"] >= 0.9
    assert (metrics["suites_run"], metrics["suites_total"]) == (1, 1)


def test_a_gate_that_waited_for_the_slot_skips_what_the_holder_passed_meanwhile(
    root: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("BLUEPRINT_RELEASE_CHAIN", "blueprint-v0.51.0")
    receipts = Receipts(root / "receipts.json")
    held = Leases(root / "leases").acquire("tests", 1, label="another gate")

    def finish() -> None:
        receipts.record("a", "k1")
        held.release()

    threading.Timer(1.0, finish).start()
    code, _out, err = _go(root, "a\tk1\nb\tk2\n", "--slots", "1", capsys=capsys)
    assert code == 0
    assert _ran(root) == ["b"]
    assert "skipped, unchanged since they passed" in err
    assert "reused a: same planner key passed in release chain blueprint-v0.51.0" in err


def test_a_malformed_plan_line_is_a_usage_error(root: Path, capsys: pytest.CaptureFixture[str]) -> None:
    code, _out, err = _go(root, "a\tb\tc\n", capsys=capsys)
    assert code == 2
    assert "plan line" in err


def test_a_run_ends_with_one_line_saying_what_ran_what_was_skipped_and_how_long(root: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _go(root, "a\tk1\n", capsys=capsys)
    _code, _out, err = _go(root, "a\tk1\nb\tk2\n", capsys=capsys)
    assert any(
        line.startswith("gate-runner: test: ran 1 of 2 suite(s)") and "1 unchanged" in line and line.endswith("s")
        for line in err.splitlines()
    )


def test_a_test_step_with_an_empty_plan_marks_the_gate_unjudged_so_no_pass_is_recorded(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    import subprocess  # noqa: PLC0415

    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", "-b", "main", str(repo)], check=True)
    git = ["git", "-c", "user.name=t", "-c", "user.email=t@t", "-C", str(repo)]
    (repo / "a.py").write_text("x = 1\n")
    subprocess.run([*git, "add", "-A"], check=True)
    subprocess.run([*git, "commit", "-qm", "c"], check=True)
    receipts = str(tmp_path / "receipts.json")
    assert main(["start", "--repo", str(repo), "--receipts", receipts]) == 0
    assert (
        main(["test", "--receipts", receipts, "--lease-root", str(tmp_path / "l"), "--cwd", str(repo), "--", "true"], stdin=io.StringIO(""))
        == 0
    )
    assert main(["passed", "--repo", str(repo), "--receipts", receipts]) == 0
    assert "judged nothing" in capsys.readouterr().err
    assert not GateState(repo, Receipts(tmp_path / "receipts.json"), dict(os.environ)).green("check")


def test_the_steps_command_takes_the_gate_lease_before_it_decides_what_to_skip(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from contextlib import contextmanager  # noqa: PLC0415

    from gate_runner import cli  # noqa: PLC0415

    order: list[str] = []

    @contextmanager
    def fake_hold(*_a: object, **_k: object):
        order.append("lease")
        yield dict(__import__("os").environ)

    def fake_decide(*_a: object, **_k: object) -> tuple[dict[str, str], dict[str, str]]:
        order.append("decide")
        return {}, {}

    monkeypatch.setattr(cli, "hold", fake_hold)
    monkeypatch.setattr(cli, "_decide", fake_decide)
    monkeypatch.setattr(cli, "run_and_report", lambda *_a, **_k: 0)
    assert main(["steps", "--repo", str(tmp_path), "--lease-root", str(tmp_path / "l"), "one"]) == 0
    assert order == ["lease", "decide"]


def test_a_notice_is_dropped_to_stderr_when_its_descriptor_number_names_another_pipe(
    monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture[str]
) -> None:
    read, write = os.pipe()
    other_read, other_write = os.pipe()
    try:
        for name, value in descriptors.announce({}, write).items():
            monkeypatch.setenv(name, value)
        os.dup2(other_write, write)
        cli_notice("reused number")
        os.set_blocking(other_read, False)
        with pytest.raises(BlockingIOError):
            os.read(other_read, 100)
    finally:
        for fd in (read, write, other_read, other_write):
            os.close(fd)
    assert "reused number" in capfd.readouterr().err


def test_a_terminated_test_verb_takes_the_suite_runner_tree_with_it(tmp_path: Path) -> None:
    pid_pipe, alive_pipe = tmp_path / "pid", tmp_path / "alive"
    os.mkfifo(pid_pipe)
    os.mkfifo(alive_pipe)
    watcher = os.open(alive_pipe, os.O_RDONLY | os.O_NONBLOCK)
    runner = f"sleep 300 > {shlex.quote(str(alive_pipe))} & echo $! > {shlex.quote(str(pid_pipe))}; wait"
    gate = subprocess.Popen(
        [sys.executable, "-m", "gate_runner", "test", "--receipts", str(tmp_path / "r"), "--", "/bin/sh", "-c", runner],
        cwd=tmp_path,
        stdin=subprocess.PIPE,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        text=True,
    )
    try:
        assert gate.stdin is not None
        gate.stdin.write("a.py\n")
        gate.stdin.close()
        with pid_pipe.open() as reader:
            reader.read()
        gate.send_signal(signal.SIGTERM)
        gate.wait(timeout=30)
        ready, _, _ = select.select([watcher], (), (), 10)
        assert ready, "the sleeper outlived the terminated gate"
        assert os.read(watcher, 1) == b""
    finally:
        os.close(watcher)
        if gate.poll() is None:
            gate.kill()
            gate.wait()


@pytest.mark.parametrize(
    "case",
    [
        (3, "4", True, 24, 3),
        (2, "invalid", True, 24, 2),
        (None, "3", True, 24, 3),
        (None, None, True, 24, 1),
        (None, None, False, None, 1),
        (None, None, False, 1, 1),
        (None, None, False, 6, 1),
        (None, None, False, 11, 1),
        (None, None, False, 12, 2),
        (None, None, False, 48, 2),
    ],
)
def test_test_slots_follow_the_flag_environment_scanner_and_cpu_count(
    root: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    case: tuple[int | None, str | None, bool, int | None, int],
) -> None:
    slots, configured, scanned, cpus, expected = case
    bin_dir = root / "bin"
    bin_dir.mkdir()
    if scanned:
        scanner = bin_dir / "mdatp"
        scanner.write_text("#!/bin/sh\n")
        scanner.chmod(0o755)
    monkeypatch.setenv("PATH", str(bin_dir))
    if configured is not None:
        monkeypatch.setenv("GATE_TEST_SLOTS", configured)
    monkeypatch.setattr(os, "cpu_count", lambda: cpus)
    (root / "runner.py").write_text(SLOT_RUNNER.replace("EXPECTED", str(expected)), encoding="utf-8")
    code, out, err = _go(root, "a\t\n", *([] if slots is None else ["--slots", str(slots)]), capsys=capsys)
    assert code == 0, out + err


def test_two_test_slots_run_beside_an_older_runner_without_reading_its_limit(root: Path, capsys: pytest.CaptureFixture[str]) -> None:
    leases = Leases(root / "leases")
    with leases.acquire("tests", 1, label="older gate"):
        assert _go(root, "a\t\n", "--slots", "2", capsys=capsys)[0] == 0
    assert (root / "leases" / "tests.limit").read_text() == "1"


SLOT_RUNNER = """
import os
from contextlib import ExitStack
from pathlib import Path
from any_lease import Leases, OwnLimit, LeaseTimeoutError

root = Path(os.environ["GATE_LEASE_ROOT"])
assert root == Path.cwd() / "leases"
leases = Leases(root)
assert len(leases.holders("tests", OwnLimit(EXPECTED))) == 1
assert os.environ["GATE_TEST_SLOTS"] == "EXPECTED"
assert int(os.environ["GATE_RUNNER_TEST_PID"]) == leases.holders("tests", OwnLimit(EXPECTED))[0].holder.pid
assert not (root / "tests.limit").exists()
with ExitStack() as stack:
    for _ in range(EXPECTED - 1):
        stack.enter_context(leases.acquire("tests", OwnLimit(EXPECTED), timeout=0))
    try:
        leases.acquire("tests", OwnLimit(EXPECTED), timeout=0)
    except LeaseTimeoutError:
        pass
    else:
        raise AssertionError("more test slots than requested")
"""
