from __future__ import annotations

import os
import subprocess
import sys
import threading
from typing import TYPE_CHECKING

import pytest
from stream_proc import proctable

from tests.consumer_replay_fixtures import isolate_replay_scratch
from tests.test_consumer_replay import commands, consumers, fake_shelf, run_git
from tests.test_consumer_smoke import fake_consumer
from tools.consumer_replay import consumer_replay as cr

_replay_scratch = pytest.fixture(autouse=True)(isolate_replay_scratch)

if TYPE_CHECKING:
    from pathlib import Path

LIMIT = 3.0

OWN_SESSION = """\
import pathlib, subprocess, sys
step = subprocess.Popen(["sleep", "300"], start_new_session=True)
(pathlib.Path(sys.argv[1]) / "pid").write_text(str(step.pid))
step.wait()
"""


def _started(tmp_path: Path) -> int:
    return int((tmp_path / "pid").read_text())


def test_a_timed_out_command_leaves_nothing_of_its_process_group_running(tmp_path: Path) -> None:
    script = "sleep 300 & echo $! > pid; wait"
    code, _ = cr.run_limited(("/bin/sh", "-c", script), tmp_path, {}, cr.Limit(LIMIT))
    assert code == 124
    assert not proctable.alive(_started(tmp_path))


def test_a_process_that_ignores_the_polite_stop_is_killed(tmp_path: Path) -> None:
    script = "trap '' TERM; sleep 300 & echo $! > pid; wait"
    code, _ = cr.run_limited(("/bin/sh", "-c", script), tmp_path, {}, cr.Limit(LIMIT, grace=0.1))
    assert code == 124
    assert not proctable.alive(_started(tmp_path))


def test_a_timed_out_command_leaves_no_session_it_started_running(tmp_path: Path) -> None:
    script = tmp_path / "runner.py"
    script.write_text(OWN_SESSION, encoding="utf-8")
    code, _ = cr.run_limited((sys.executable, "-I", "-S", str(script), str(tmp_path)), tmp_path, {}, cr.Limit(LIMIT))
    assert code == 124
    assert not proctable.alive(_started(tmp_path))


def test_an_interrupted_replay_stops_what_it_started(tmp_path: Path) -> None:
    os.mkfifo(tmp_path / "pid")
    stop = threading.Event()
    script = "sleep 300 & echo $! > pid; wait"
    running = threading.Thread(target=cr.run_limited, args=(("/bin/sh", "-c", script), tmp_path, {}, cr.Limit(300.0, stop=stop)))
    running.start()
    pid = _started(tmp_path)
    stop.set()
    running.join(timeout=60)
    assert not running.is_alive()
    assert not proctable.alive(pid)


def test_a_git_failure_is_flagged_with_its_stderr_and_the_other_consumers_stay_on_the_record(tmp_path: Path) -> None:
    root = tmp_path / "root"
    root.mkdir()
    for name in ("good", "broken"):
        fake_consumer(tmp_path / f"make-{name}").rename(root / name)
    run_git(root / "broken", "remote", "remove", "origin")
    record = cr.replay(fake_shelf(tmp_path), "HEAD", consumers("good", "broken"), root, commands(tmp_path, "ok"))
    assert record["consumers"]["good"]["flags"] == []
    [flag] = record["consumers"]["broken"]["flags"]
    assert "git" in flag
    assert "origin/main" in flag
    assert "fatal:" in flag
    assert record["green"] is False


def test_a_failed_git_command_shows_what_git_said(tmp_path: Path) -> None:
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    with pytest.raises(subprocess.CalledProcessError) as failed:
        cr.consumer_smoke.git(tmp_path, "rev-parse", "no-such-ref")
    assert "no-such-ref" in str(failed.value)
    assert "fatal" in str(failed.value)


def test_a_slow_command_is_warned_about_and_left_to_finish(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    code, out = cr.run_limited(("/bin/sh", "-c", "sleep 2; echo done"), tmp_path, {}, cr.Limit(60.0, warn_every=0.5))
    assert (code, out.strip()) == (0, "done")
    assert "WARNING /bin/sh -c sleep 2; echo done still running after 0.5s" in capsys.readouterr().out


def test_a_command_stopped_by_the_hang_limit_is_not_called_a_verdict(tmp_path: Path) -> None:
    code, out = cr.run_limited(("/bin/sh", "-c", "sleep 300"), tmp_path, {}, cr.Limit(2.0, grace=1.0))
    assert code == 124
    assert "hang limit" in out
    assert "not a verdict on the consumer" in out
