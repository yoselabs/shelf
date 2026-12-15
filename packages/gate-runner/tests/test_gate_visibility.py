"""What the gate says while it runs: a line per step, the log folder first, a heartbeat for a silent step, logs readable as they grow,
a folder per run and worktree, a JSON summary after green and red, and the exit codes (shelf-uwjl, shelf-vku1, shelf-2ncw, shelf-pks1)."""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
import textwrap
import threading
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
from any_lease import Leases
from gate_runner.gate_lease import BUSY, GATE_LEASE, LeaseBusyError, hold
from gate_runner.steps import run_and_report, run_steps

if TYPE_CHECKING:
    from typing import Protocol

    class Git(Protocol):
        """The throwaway repo `conftest.py` makes."""

        root: Path

        def git(self, *args: str) -> str: ...


FAKE = textwrap.dedent(
    """\
    #!/bin/sh
    case "$1" in
      ok) echo "ok output" ;;
      fail) echo "boom: the reason"; exit 3 ;;
      slow) sleep 2; echo slow ;;
      detailed) echo '{"top5": ["3.0s a::b"]}' > "$GATE_DETAIL_DIR/detailed.detail.json" ;;
      live) echo "first line"; touch "$MEET/a"; n=0; while [ ! -e "$MEET/b" ] && [ $n -lt 200 ]; do sleep 0.05; n=$((n+1)); done ;;
    esac
    """
)


# The fake runner is `#!/bin/sh` and calls `sleep`: a child with no PATH gets the shell's built-in default, which is not the user's
# PATH, and a host that keeps its tools elsewhere (NixOS) then has no `sleep`. The tests hand it the PATH they run under.
_PATH = {"PATH": os.environ.get("PATH", "")}


@pytest.fixture
def fake(tmp_path: Path) -> str:
    path = tmp_path / "fake-just"
    path.write_text(FAKE)
    path.chmod(0o755)
    return str(path)


def _run(fake: str, *args: str, env: dict[str, str] | None = None, cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    cmd = [sys.executable, "-m", "gate_runner", "steps", "--runner", fake, *args]
    return subprocess.run(cmd, capture_output=True, text=True, check=False, env={**os.environ, **(env or {})}, cwd=cwd)


def _folder(done: subprocess.CompletedProcess[str]) -> str:
    return done.stderr.splitlines()[0].rsplit(" ", 1)[1]


def test_the_first_line_names_the_run_and_its_log_folder_and_every_step_has_a_live_line(fake: str) -> None:
    done = _run(fake, "ok", "fail")
    lines = done.stderr.splitlines()
    assert re.fullmatch(r"gate: run \S+ logs \S+gate-logs/\S+", lines[0])
    assert "gate ok: running" in lines
    assert any(re.fullmatch(r"gate ok: pass \d+s", line) for line in lines)
    assert any(re.fullmatch(r"gate fail: FAIL \(exit 3\) \d+s", line) for line in lines)
    assert lines.index("gate ok: running") < next(i for i, line in enumerate(lines) if line.startswith("gate ok: pass"))
    folder = _folder(done)
    assert "boom: the reason" in Path(f"{folder}/fail.log").read_text(encoding="utf-8")
    assert f"log: {folder}/fail.log" in done.stderr


def test_a_skipped_step_has_its_live_line_without_the_scanned_prefix() -> None:
    said: list[str] = []
    report = run_steps(["a"], env={}, runner="true", skip={"a": "skipped a: receipt 1a2b3c4d"}, progress=said.append)
    assert said == ["gate a: skipped (receipt 1a2b3c4d)"]
    assert report.steps[0].log == "skipped a: receipt 1a2b3c4d\n"  # the line other tools scan for is untouched


def test_a_step_silent_past_the_heartbeat_is_reported_still_running_with_its_log(fake: str) -> None:
    said: list[str] = []
    # A short path of its own: the line is cut at LINE_CAP, and a `tmp_path` under a gate run's temp root is long enough to be cut.
    with tempfile.TemporaryDirectory() as raw:
        logs = Path(raw).resolve() / "run"
        logs.mkdir()
        report = run_steps(["slow"], env=_PATH, runner=fake, progress=said.append, heartbeat=0.2, logs=logs)
        assert report.failed == ()
        beats = [line for line in said if "still running" in line]
        assert beats
        assert re.fullmatch(rf"gate slow: still running \d+s, last output \d+s ago \| log {re.escape(str(logs / 'slow.log'))}", beats[0])


def test_no_heartbeat_when_it_is_off(fake: str) -> None:
    said: list[str] = []
    run_steps(["slow"], env=_PATH, runner=fake, progress=said.append, heartbeat=0)
    assert not any("still running" in line for line in said)


def test_a_log_is_readable_while_its_step_runs(fake: str, tmp_path: Path) -> None:
    logs = tmp_path / "run"
    logs.mkdir()
    env = {**os.environ, "MEET": str(tmp_path)}
    runner = threading.Thread(target=lambda: run_steps(["live"], env=env, runner=fake, logs=logs))
    runner.start()
    try:
        for _ in range(400):
            if (tmp_path / "a").exists():
                break
            threading.Event().wait(0.05)
        assert (tmp_path / "a").exists()
        assert (logs / "live.log").read_text() == "first line\n"  # the step is still running: nothing waits for its end
    finally:
        (tmp_path / "b").touch()
        runner.join(30)


def test_two_worktrees_never_share_a_log_folder(fake: str, repo: Git, tmp_path: Path) -> None:
    other = tmp_path / "other"
    repo.git("worktree", "add", "-q", "-b", "side", str(other))
    env = {"GATE_LOG_ROOT": ""}  # the suite's private root off: the real, per-worktree one
    one = _folder(_run(fake, "ok", env=env, cwd=repo.root))
    two = _folder(_run(fake, "ok", env=env, cwd=other))
    assert one != two
    shared = str(repo.root.resolve() / ".git" / "gate-logs")
    assert os.path.realpath(one).startswith(shared)
    assert "/worktrees/" in os.path.realpath(two)  # a linked worktree's own git directory, not the shared one


@pytest.mark.slow(budget=60, reason="starts two real gate CLIs and reads their persisted summaries: 25 s under load")
def test_a_summary_exists_after_a_green_run_and_after_a_red_one(fake: str, tmp_path: Path) -> None:
    green = _run(fake, "ok")
    body = json.loads((tmp_path / "gate-logs" / "summary.json").read_text())
    assert body["state"] == "ok"
    assert body["steps"]["ok"]["status"] == "pass"
    assert body["steps"]["ok"]["why"]
    assert body["steps"]["ok"]["rerun"] == f"{fake} ok"
    assert body["rerun"].endswith(" steps --runner " + fake + " ok")
    assert isinstance(body["load_average"], list)
    assert (tmp_path / _folder(green).removeprefix(str(tmp_path)).lstrip("/") / "summary.json").is_file()  # and in the run's own folder
    red = _run(fake, "ok", "fail")
    latest = json.loads((tmp_path / "gate-logs" / "summary.json").read_text())  # the worktree's latest, beside the run folders
    assert latest["run"] in red.stderr.splitlines()[0]
    assert latest["state"] == "FAIL (exit 1)"
    assert {name: s["status"] for name, s in latest["steps"].items()} == {"ok": "pass", "fail": "FAIL"}


def test_a_summary_holds_the_load_at_start_at_end_and_the_highest_seen(fake: str, tmp_path: Path) -> None:
    _run(fake, "ok")
    body = json.loads((tmp_path / "gate-logs" / "summary.json").read_text())
    start, end, top = body["load_start"], body["load_end"], body["load_max"]
    assert all(isinstance(v, float) and v >= 0 for v in (start, end, top))
    assert top >= max(start, end)


def test_a_gate_over_its_budget_prints_the_load_it_ran_under(fake: str) -> None:
    done = _run(fake, "slow", "--gate-budget", "1")
    over = next(line for line in done.stderr.splitlines() if "over the 1s gate budget" in line)
    assert re.search(r"load [\d.]+ -> [\d.]+ \(max [\d.]+\)", over)


def test_a_step_may_leave_detail_in_the_run_folder_and_the_summary_shows_it(fake: str, tmp_path: Path) -> None:
    _run(fake, "ok", "detailed")
    steps = json.loads((tmp_path / "gate-logs" / "summary.json").read_text())["steps"]
    assert steps["detailed"]["detail"] == {"top5": ["3.0s a::b"]}
    assert "detail" not in steps["ok"]


def test_a_log_folder_that_cannot_be_written_does_not_fail_the_gate(fake: str, tmp_path: Path) -> None:
    blocked = tmp_path / "file"
    blocked.write_text("not a folder")
    sandbox = {"GATE_LOG_ROOT": str(blocked / "logs")}
    done = _run(fake, "ok", "fail", env=sandbox)
    assert done.returncode == 1  # the failing step, not the logs
    assert "logs are not kept" in done.stderr
    assert "boom: the reason" in done.stderr  # a failed step's log is still printed
    assert _run(fake, "ok", env=sandbox).returncode == 0


def test_a_gate_that_fails_inside_exits_70_not_1(fake: str, tmp_path: Path) -> None:
    said: list[str] = []
    code = run_and_report(
        ["ok"], env={}, runner=fake, step_budget=60, gate_budget=180, say=said.append, logs=tmp_path / "missing", heartbeat=0
    )
    assert code == 70
    assert any("internal error running ok" in line for line in said)


def test_wait_zero_fails_at_once_with_75_naming_the_holder_its_branch_and_bead(fake: str, tmp_path: Path) -> None:
    root = tmp_path / "leases"
    with Leases(root).acquire(GATE_LEASE, 1, label="gate in /other (branch side, bead shelf-1234): lint test"):
        done = _run(fake, "ok", "--lease-root", str(root), "--wait", "0", "--gate-slots", "1")
    assert done.returncode == BUSY == 75
    assert "gate: busy: waiting for a gate slot, held by gate in /other (branch side, bead shelf-1234): lint test (pid" in done.stderr
    assert "not waiting (--wait 0)" in done.stderr


def test_the_gate_labels_its_lease_with_repo_branch_bead_and_steps(fake: str, repo: Git, tmp_path: Path) -> None:
    root = tmp_path / "leases"
    env = {k: v for k, v in os.environ.items() if not k.startswith("GATE_BEAD")}
    held = subprocess.Popen(
        [sys.executable, "-m", "gate_runner", "steps", "--runner", fake, "--lease-root", str(root), "--bead", "shelf-9", "slow", "ok"],
        cwd=repo.root,
        env=env,
        stderr=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
    )
    try:
        label = ""
        for _ in range(300):
            occupants = Leases(root).holders(GATE_LEASE, 1)
            label = (occupants[0].holder.label or "") if occupants and occupants[0].holder else ""
            if label:
                break
            threading.Event().wait(0.05)
        assert label == f"gate in {repo.root.resolve()} (branch main, bead shelf-9): slow ok"
    finally:
        held.communicate(timeout=60)


def test_hold_raises_busy_after_the_wait_total_and_names_the_holder(tmp_path: Path) -> None:
    with (
        Leases(tmp_path).acquire(GATE_LEASE, 1, label="gate in /other (branch b, bead x)"),
        pytest.raises(LeaseBusyError, match=r"held by gate in /other \(branch b, bead x\)"),
        hold(tmp_path, slots=1, wait_limit=5.0, label="me", env={}, say=lambda _line: None, poll=0.02, wait_total=0.0),
    ):
        pytest.fail("the slot is held: the block must not run")


def test_a_holder_with_this_repos_prefix_is_the_same_repos_gate(tmp_path: Path) -> None:
    first = Leases(tmp_path).acquire(GATE_LEASE, 1, label="gate in /me (branch b): lint")
    threading.Timer(0.2, first.release).start()
    said: list[str] = []
    mine = "gate in /me"
    with hold(tmp_path, slots=1, wait_limit=5.0, label=f"{mine} (branch c): test", same=mine, env={}, say=said.append, poll=0.02):
        pass
    assert "a gate already runs in this repo" in said[0]


def test_help_lists_the_exit_codes() -> None:
    done = subprocess.run([sys.executable, "-m", "gate_runner", "steps", "--help"], capture_output=True, text=True, check=True)
    text = " ".join(done.stdout.split())
    for code in ("0 every step passed", "1 a check failed", "70 the gate itself failed", "75 the gate slot is held"):
        assert code in text
