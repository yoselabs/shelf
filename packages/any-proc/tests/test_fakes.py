"""The fakes answer in memory, report limits without sleeping and refuse a real spawn."""

from __future__ import annotations

import shutil
import subprocess
import sys
from typing import TYPE_CHECKING

import pytest
import stream_proc
from any_proc import fakes

if TYPE_CHECKING:
    from pathlib import Path


def test_a_registered_command_is_answered_without_a_process() -> None:
    with fakes.install() as procs:
        procs.fake("just check", fakes.exits(3, "red\n"))
        lines: list[str] = []
        result = stream_proc.run(["just", "check"], on_stdout=lines.append, timeout=5)
    assert (result.returncode, lines) == (3, ["red\n"])
    assert procs.ran("just check") == 1
    procs.check()


def test_subprocess_run_and_capture_are_answered_too() -> None:
    with fakes.install() as procs:
        procs.fake("tool --x", fakes.exits(0, "hi"))
        done = subprocess.run(["tool", "--x"], capture_output=True, text=True, check=True)
        captured = stream_proc.capture(["tool", "--x"], timeout=5)
    assert (done.stdout, captured.text, captured.exit) == ("hi", "hi", 0)


def test_a_check_true_run_that_fails_raises_like_the_real_one() -> None:
    with fakes.install() as procs:
        procs.fake("bad", fakes.exits(2))
        with pytest.raises(subprocess.CalledProcessError):
            subprocess.run(["bad"], check=True)
    procs.check()


def test_a_fake_past_the_limit_is_stopped_there_and_nothing_sleeps() -> None:
    with fakes.install() as procs:
        procs.fake("slow", fakes.takes(120))
        procs.fake("never", fakes.hangs())
        slow = stream_proc.run(["slow"], timeout=30)
        fine = stream_proc.run(["slow"], timeout=300)
        never = stream_proc.capture(["never"], timeout=1)
    assert (slow.timed_out, fine.timed_out, never.timed_out, never.exit) == ("wall", None, True, 124)


def test_a_command_with_arguments_matches_by_prefix_and_an_env_prefix_is_read() -> None:
    seen: list[tuple[str, ...]] = []

    def fn(cwd: Path, env: object) -> tuple[int, str]:
        seen.append(procs.argv)
        return 0, str(dict(env).get("K"))  # type: ignore[call-overload]  # reason: env is the Mapping the fake is given

    with fakes.install() as procs:
        procs.fake("git log", fn, args=True)
        out = stream_proc.capture(["env", "K=v", "git", "log", "-1"], timeout=5)
    assert (out.text, seen) == ("v", [("git", "log", "-1")])


def test_appends_counts_runs_in_a_file(tmp_path: Path) -> None:
    with fakes.install() as procs:
        procs.fake("tick", fakes.appends(tmp_path / "n"))
        for _ in range(3):
            stream_proc.run(["tick"], timeout=5)
    assert (tmp_path / "n").read_text() == "111"


def test_a_real_spawn_fails_the_test_naming_its_argv() -> None:
    with fakes.install() as procs:
        with pytest.raises(AssertionError, match="real-thing"):
            subprocess.Popen(["real-thing", "--flag"])
        with pytest.raises(AssertionError, match="spawned a real process"):
            procs.check()


def test_which_finds_a_fake_program() -> None:
    with fakes.install() as procs:
        procs.fake("onlyfake go", fakes.exits(0))
        assert shutil.which("onlyfake") == "/fakes/onlyfake"
        assert shutil.which("definitely-not-a-program-xyz") is None


def test_unguarded_runs_an_unregistered_command_for_real_and_counts_the_spawn() -> None:
    with fakes.install(guarded=False) as procs:
        procs.fake("registered", fakes.exits(0))
        real = stream_proc.capture([sys.executable, "-c", "print('x')"], timeout=20)
    assert real.text.strip() == "x"
    procs.check(must_spawn=True)


def test_a_real_process_test_that_never_spawned_fails() -> None:
    with fakes.install(guarded=False) as procs:
        procs.fake("registered", fakes.exits(0))
        stream_proc.run(["registered"], timeout=5)
    with pytest.raises(AssertionError, match="never started"):
        procs.check(must_spawn=True)
