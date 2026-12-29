from __future__ import annotations

import os
import shutil
import subprocess

import pytest
from stream_proc import stop_tree

ROUNDS = 20
SHELLS = [shutil.which(name) or pytest.fail(f"no {name} on PATH: this test needs it") for name in ("sh", "bash")]
SCRIPTS = ["sleep 30 & wait", "sleep 30 & wait; exit 0", "(sleep 30 & wait) & wait"]


@pytest.mark.parametrize("script", SCRIPTS)
@pytest.mark.parametrize("shell", SHELLS)
def test_a_stopped_shell_waiting_on_a_background_job_is_killed_not_a_success(shell: str, script: str) -> None:
    for _ in range(ROUNDS):
        with subprocess.Popen(
            [shell, "-x", "-c", script],
            start_new_session=True,
            stderr=subprocess.PIPE,
            env={"PATH": os.environ["PATH"], "PS4": "+ "},
        ) as p:
            try:
                assert p.stderr is not None
                waiting, sleeping = 0, False
                while waiting < script.count("wait") or not sleeping:
                    line = p.stderr.readline()
                    assert line, "shell exited before its background job and wait started"
                    words = line.split()
                    waiting += words[-1:] == [b"wait"]
                    sleeping |= words[-2:] == [b"sleep", b"30"]
                assert stop_tree(p, grace=2.0) == ()
                assert p.returncode is not None
                assert p.returncode < 0, f"{shell} -c {script!r} exited {p.returncode} instead of dying by signal"
            finally:
                if p.poll() is None:
                    stop_tree(p)
