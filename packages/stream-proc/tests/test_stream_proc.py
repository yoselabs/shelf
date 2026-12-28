from __future__ import annotations

import os
import signal
import subprocess
import sys
import threading
import time
from typing import TYPE_CHECKING, cast, override

import pytest
import stream_proc
from stream_proc import Proc, Result, proctable, run, runner, stop_tree
from stream_proc import hold as hold_module
from stream_proc.hold import TermHold, popen_held
from stream_proc.stall import Stall

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator
    from pathlib import Path

PY = sys.executable
needs_proc = pytest.mark.skipif(not proctable.has_table(), reason="needs a process table")


def py(code: str) -> list[str]:
    return [PY, "-c", code]


def test_large_output_on_both_streams_does_not_deadlock() -> None:
    code = "import sys\nfor i in range(60000):\n    sys.stdout.write('o' * 80 + '\\n')\n    sys.stderr.write('e' * 80 + '\\n')\n"
    out: list[str] = []
    err: list[str] = []
    res = run(py(code), on_stdout=out.append, on_stderr=err.append, timeout=60)
    assert (res.returncode, res.timed_out, res.signal) == (0, None, None)
    assert len(out) == len(err) == 60000


def test_torn_last_line_is_flushed_and_exit_code_kept() -> None:
    out: list[str] = []
    res = run(py("import sys; sys.stdout.write('a\\nb'); sys.exit(3)"), on_stdout=out.append)
    assert out == ["a\n", "b"]
    assert res.returncode == 3


def test_result_names_the_child_for_good() -> None:
    res = run(py("pass"))
    assert isinstance(res, Result)
    assert res.pid == res.pgid > 1
    assert res.secs >= 0
    if proctable.has_table():
        assert res.start


def test_a_failing_callback_is_not_called_again_and_run_raises_its_error_after_the_child_ended() -> None:
    seen: list[str] = []
    failure = RuntimeError("bad line")

    def bad(line: str) -> None:
        seen.append(line)
        raise failure

    with pytest.raises(RuntimeError) as caught:
        run(py("print(1); print(2)"), on_stdout=bad)
    assert caught.value is failure
    assert seen == ["1\n"]


def test_wall_timeout_stops_the_child() -> None:
    res = run(py("import time; time.sleep(60)"), timeout=0.4, grace=1)
    assert res.timed_out == "wall"
    assert res.returncode is None
    assert res.signal == signal.SIGTERM
    assert res.survivors == ()


def test_idle_timeout_counts_silence_not_runtime() -> None:
    res = run(py("import time\nprint('x', flush=True)\ntime.sleep(60)"), idle=0.5, grace=1)
    assert res.timed_out == "idle"


@needs_proc
def test_a_silent_sleeping_tree_is_stopped_by_stall() -> None:
    res = run(py("import time; time.sleep(30)"), stall=0.2, timeout=4, grace=0.1)
    assert res.timed_out == "stall"
    assert res.survivors == ()


@needs_proc
def test_partial_output_keeps_a_sleeping_tree_alive() -> None:
    code = "import time, sys\nfor _ in range(8):\n    sys.stdout.write('.')\n    sys.stdout.flush()\n    time.sleep(0.04)\n"
    res = run(py(code), stall=0.2, timeout=2, grace=0.1)
    assert (res.returncode, res.timed_out) == (0, None)


@pytest.mark.parametrize(
    ("snapshots", "expected"),
    [
        ([{1: 0.0}, {1: 0.02}, {1: 0.04}, {1: 0.06}], True),
        ([{1: 0.0}, {1: 0.6}, {1: 1.2}, {1: 1.8}], False),
        ([{1: 0.0, 2: 8.0}, {1: 0.6}, {1: 1.2}, {1: 1.8}], False),
        ([{1: 0.0}, {1: 0.0, 2: 0.0}, {1: 0.0, 3: 0.0}, {1: 0.0, 4: 0.0}], False),
        ([{1: 0.0}, {}, {}, {}], False),
        ([{1: 0.0}, {1: 0.0}, {}, {1: 0.0}], False),
    ],
)
def test_stall_needs_continuous_evidence_of_negligible_tree_cpu(snapshots: list[dict[int, float]], *, expected: bool) -> None:
    rows = iter(snapshots)
    monitor = Stall(
        1, 0.0, table=lambda: {pid: Proc(pid, 0 if pid == 1 else 1, 1, 1, str(pid), "S", cpu) for pid, cpu in next(rows).items()}
    )
    decisions = [monitor.expired(now=float(n), last_output=0.0, seconds=2.5) for n in range(4)]
    assert decisions[-1] is expected


def test_output_resets_the_stall_window() -> None:
    monitor = Stall(1, 0.0, table=lambda: {1: Proc(1, 0, 1, 1, "1", "S")})
    assert not monitor.expired(now=0.0, last_output=0.0, seconds=2.5)
    assert not monitor.expired(now=3.0, last_output=2.0, seconds=2.5)
    assert monitor.expired(now=5.0, last_output=2.0, seconds=2.5)


def test_cpu_is_sampled_every_two_seconds() -> None:
    sampled: list[int] = []

    def table() -> dict[int, Proc]:
        sampled.append(1)
        return {1: Proc(1, 0, 1, 1, "1", "S")}

    monitor = Stall(1, 0.0, table=table)
    for n in range(301):
        monitor.sampled(now=n / 100, last_output=0.0, seconds=300)
    assert len(sampled) == 2


def test_steady_output_keeps_an_idle_child_running() -> None:
    code = "import time\nfor _ in range(15):\n    print('x', flush=True)\n    time.sleep(0.1)\n"
    res = run(py(code), idle=0.6)
    assert (res.timed_out, res.returncode) == (None, 0)


def test_stop_flag_stops_the_child() -> None:
    flag = threading.Event()

    def on_line(line: str) -> None:
        flag.set()

    res = run(py("import time\nprint('up', flush=True)\ntime.sleep(60)"), on_stdout=on_line, stop=flag, grace=1)
    assert res.timed_out == "stopped"
    assert res.survivors == ()


def test_sigterm_ignoring_child_gets_sigkill() -> None:
    flag = threading.Event()
    code = "import signal, time\nsignal.signal(signal.SIGTERM, signal.SIG_IGN)\nprint('up', flush=True)\ntime.sleep(60)"
    res = run(py(code), on_stdout=lambda _l: flag.set(), stop=flag, grace=0.3)
    assert res.timed_out == "stopped"
    assert res.signal == signal.SIGKILL


GRANDCHILD = (
    "import subprocess, sys, time\n"
    "g = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'], start_new_session=True)\n"
    "print(g.pid, flush=True)\n"
    "time.sleep(60)\n"
)


@needs_proc
def test_grandchild_in_its_own_session_is_dead_after_stop() -> None:
    flag = threading.Event()
    seen: list[int] = []

    def on_line(line: str) -> None:
        seen.append(int(line))
        flag.set()

    res = run(py(GRANDCHILD), on_stdout=on_line, stop=flag, grace=1)
    gpid = seen[0]
    assert res.survivors == ()
    assert not proctable.alive(gpid)
    assert os.getpgid(os.getpid()) != gpid


@needs_proc
def test_liveness_is_pid_reuse_safe() -> None:
    me = os.getpid()
    start = proctable.proc_start(me)
    assert start
    assert proctable.alive(me, start)
    assert not proctable.alive(me, start + "0")
    assert not proctable.alive(None)


def test_descendants_walks_a_table() -> None:
    def row(pid: int, ppid: int) -> Proc:
        return Proc(pid, ppid, pid, pid, "1", "S")

    rows = {r.pid: r for r in (row(2, 1), row(3, 2), row(4, 3), row(9, 8))}
    assert [r.pid for r in proctable.descendants(2, rows)] == [3, 4]


def test_stop_tree_never_signals_a_group_that_is_ours() -> None:
    p = subprocess.Popen(py("import time; time.sleep(60)"))
    try:
        assert stop_tree(p, grace=1) == ()
        assert p.returncode is not None
        os.kill(os.getpid(), 0)
    finally:
        p.kill()
        p.wait()


class StopSignalError(Exception):
    pass


@pytest.fixture
def raising_term() -> Iterator[None]:
    def handler(_s: int, _f: object) -> None:
        raise StopSignalError

    old = signal.signal(signal.SIGTERM, handler)
    yield
    signal.signal(signal.SIGTERM, old)


def test_term_hold_defers_the_signal_until_replay(raising_term: None) -> None:
    with TermHold() as hold:
        os.kill(os.getpid(), signal.SIGTERM)
        assert hold.held
    with pytest.raises(StopSignalError):
        hold.replay()


def test_sigterm_between_fork_and_assignment_still_stops_the_child(raising_term: None, monkeypatch: pytest.MonkeyPatch) -> None:
    spawned: list[subprocess.Popen[bytes]] = []
    real: Callable[..., subprocess.Popen[bytes]] = hold_module.MeasuredPopen

    def popen_then_term(*args: object, **kwargs: object) -> subprocess.Popen[bytes]:
        child = real(*args, **kwargs)
        spawned.append(child)
        os.kill(os.getpid(), signal.SIGTERM)
        return child

    monkeypatch.setattr(hold_module, "MeasuredPopen", popen_then_term)
    with pytest.raises(StopSignalError):
        run(py("import time; time.sleep(60)"), grace=1)
    monkeypatch.undo()
    child = spawned[0]
    assert child.returncode is not None
    assert not proctable.alive(child.pid) or not proctable.has_table()


def test_ctrl_c_during_the_spawn_still_stops_the_whole_tree(monkeypatch: pytest.MonkeyPatch) -> None:
    spawned: list[subprocess.Popen[bytes]] = []
    real: Callable[..., subprocess.Popen[bytes]] = hold_module.MeasuredPopen

    def popen_then_int(*args: object, **kwargs: object) -> subprocess.Popen[bytes]:
        child = real(*args, **kwargs)
        spawned.append(child)
        os.kill(os.getpid(), signal.SIGINT)
        return child

    monkeypatch.setattr(hold_module, "MeasuredPopen", popen_then_int)
    tree = "import subprocess, sys, time; subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(300)']); time.sleep(300)"
    try:
        with pytest.raises(KeyboardInterrupt):
            run(py(tree), grace=1)
        monkeypatch.undo()
        assert not stream_proc.group_alive(spawned[0].pid)
    finally:
        if stream_proc.group_alive(spawned[0].pid):
            os.killpg(spawned[0].pid, signal.SIGKILL)
            spawned[0].wait()


def test_a_signal_held_during_a_failed_spawn_is_not_lost(monkeypatch: pytest.MonkeyPatch) -> None:
    def int_then_fail(*_args: object, **_kwargs: object) -> subprocess.Popen[bytes]:
        os.kill(os.getpid(), signal.SIGINT)
        raise FileNotFoundError

    monkeypatch.setattr(hold_module, "MeasuredPopen", int_then_fail)
    with pytest.raises(KeyboardInterrupt):
        popen_held(["no-such-program"])
    assert signal.getsignal(signal.SIGINT) is signal.default_int_handler


def test_popen_held_returns_the_child_and_its_hold() -> None:
    p, hold = popen_held(py("pass"))
    hold.replay()
    assert p.wait() == 0


def test_public_names() -> None:
    assert set(stream_proc.__all__) >= {"run", "Result", "stop_tree", "alive", "proc_start", "TermHold", "popen_held"}


def test_a_deadline_is_met_roughly() -> None:
    t = time.monotonic()
    run(py("import time; time.sleep(60)"), timeout=0.3, grace=1)
    assert time.monotonic() - t < 5


@needs_proc
def test_table_rows_carry_cpu_and_command() -> None:
    row = proctable.table()[os.getpid()]
    assert (row.ppid, row.pgid) == (os.getppid(), os.getpgrp())
    assert row.cpu_s >= 0
    assert row.cmd
    assert [r.pid for r in proctable.descendants(os.getppid())].count(os.getpid()) == 1


class _Child:
    def __init__(self, polls: int) -> None:
        self.polls, self.waits = polls, []

    def poll(self) -> int | None:
        return None

    def wait(self, timeout: float) -> int:
        if self.polls == 0:
            return 0
        self.polls -= 1
        self.waits.append(timeout)
        cmd = "child"
        raise subprocess.TimeoutExpired(cmd, timeout)


def test_waiting_for_a_child_starts_short_and_doubles_up_to_20_ms(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(runner.time, "sleep", lambda _s: pytest.fail("the unbounded sleep is back"))
    child = _Child(polls=8)
    now = time.monotonic()
    assert runner._wait(child, t0=now, last=[now], timeout=None, idle=None, stop=None) is None  # type: ignore[arg-type]
    assert child.waits == [0.001, 0.002, 0.004, 0.008, 0.016, 0.02, 0.02, 0.02]


class _TimedChild:
    pid = 123
    stdin = stdout = stderr = None
    peak_rss = None

    def __init__(self, now: list[float], exit_at: float) -> None:
        self.now, self.exit_at = now, exit_at
        self.returncode: int | None = None
        self.waits: list[tuple[float, float]] = []

    def poll(self) -> int | None:
        if self.now[0] >= self.exit_at:
            self.returncode = 0
        return self.returncode

    def wait(self, timeout: float) -> int:
        self.waits.append((self.now[0], timeout))
        end = self.now[0] + timeout
        if self.exit_at <= end:
            self.now[0] = self.exit_at + 0.011
            self.returncode = 0
            return 0
        self.now[0] = end
        cmd = "child"
        raise subprocess.TimeoutExpired(cmd, timeout)


@pytest.mark.parametrize("limit", ["wall", "idle"])
@pytest.mark.parametrize("with_stop", [False, True])
@pytest.mark.parametrize("already_exited", [False, True])
def test_a_timed_out_wait_cannot_become_success_in_the_gap_before_poll(
    monkeypatch: pytest.MonkeyPatch, limit: str, with_stop: bool, already_exited: bool
) -> None:
    now = [0.0]

    class Child(_TimedChild):
        @override
        def poll(self) -> int | None:
            if now[0] >= 0.010:
                now[0] = 0.013
            return super().poll()

    child = Child(now, exit_at=0.0 if already_exited else 0.012)
    process = cast("subprocess.Popen[bytes]", child)

    def spawn(*_args: object, **_kwargs: object) -> tuple[subprocess.Popen[bytes], TermHold]:
        return process, TermHold()

    def stop_tree(_p: object, **_kwargs: object) -> tuple[int, ...]:
        child.poll()
        return ()

    monkeypatch.setattr(runner.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(runner, "popen_held", spawn)
    monkeypatch.setattr(runner.proctable, "proc_start", lambda _pid: "start")
    monkeypatch.setattr(runner, "stop_tree", stop_tree)
    result = run(
        ["child"],
        timeout=0.010 if limit == "wall" else None,
        idle=0.010 if limit == "idle" else None,
        stop=threading.Event() if with_stop else None,
    )
    assert result.timed_out == (None if already_exited else limit)
    assert result.returncode == 0
    if already_exited:
        assert child.waits == []
    else:
        assert sum(duration for _, duration in child.waits) == pytest.approx(0.010)
        assert now[0] == 0.013


@pytest.mark.parametrize(
    ("exit_at", "entry", "limit", "with_stop"),
    [
        pytest.param(0.047, "run", "wall", False, id="just-before-run-wall-False"),
        pytest.param(0.047, "run", "wall", True, id="just-before-run-wall-True"),
        pytest.param(0.047, "run", "idle", False, id="just-before-run-idle-False"),
        pytest.param(0.047, "run", "idle", True, id="just-before-run-idle-True"),
        pytest.param(0.047, "run_registered", "wall", False, id="just-before-run_registered-wall-False"),
        pytest.param(0.047, "run_registered", "wall", True, id="just-before-run_registered-wall-True"),
        pytest.param(0.047, "capture", "wall", False, id="just-before-capture-wall-False"),
        pytest.param(0.047, "run_inherited", "wall", False, id="just-before-run_inherited-wall-False"),
        pytest.param(0.052, "run", "wall", False, id="late-run-wall-False"),
        pytest.param(0.052, "run", "wall", True, id="late-run-wall-True"),
        pytest.param(0.052, "run", "idle", False, id="late-run-idle-False"),
        pytest.param(0.052, "run", "idle", True, id="late-run-idle-True"),
        pytest.param(0.052, "run_registered", "wall", False, id="late-run_registered-wall-False"),
        pytest.param(0.052, "run_registered", "wall", True, id="late-run_registered-wall-True"),
        pytest.param(0.052, "capture", "wall", False, id="late-capture-wall-False"),
        pytest.param(0.052, "run_inherited", "wall", False, id="late-run_inherited-wall-False"),
    ],
)
def test_exit_before_the_deadline_succeeds_even_when_observed_after_it(
    monkeypatch: pytest.MonkeyPatch, entry: str, limit: str, with_stop: bool, exit_at: float
) -> None:
    now = [0.0]
    child = _TimedChild(now, exit_at)
    process = cast("subprocess.Popen[bytes]", child)

    def spawn(*_args: object, **_kwargs: object) -> tuple[subprocess.Popen[bytes], TermHold]:
        return process, TermHold()

    def stop_tree(_p: object, **_kwargs: object) -> tuple[int, ...]:
        child.returncode = -signal.SIGTERM
        return ()

    monkeypatch.setattr(runner.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(runner, "popen_held", spawn)
    monkeypatch.setattr(runner, "popen_registered", spawn)
    monkeypatch.setattr(runner.proctable, "proc_start", lambda _pid: "start")
    monkeypatch.setattr(runner, "stop_tree", stop_tree)
    monkeypatch.setattr(sys.modules["stream_proc.capture"], "popen_held", spawn)
    monkeypatch.setattr(sys.modules["stream_proc.capture"], "stop_tree", stop_tree)
    flag = threading.Event() if with_stop else None
    if flag is not None:
        monkeypatch.setattr(flag, "wait", lambda _timeout: pytest.fail("wait on the process, not the stop event"))
    late = exit_at > 0.05
    if entry == "run":
        result = run(["child"], timeout=0.05 if limit == "wall" else 0.08, idle=0.05 if limit == "idle" else 0.08, stop=flag)
        assert (result.returncode, result.timed_out) == ((None, limit) if late else (0, None))
    elif entry == "run_registered":
        result = stream_proc.run_registered(["child"], registered=lambda _who: None, env={}, timeout=0.05, stop=flag)
        assert (result.returncode, result.timed_out) == ((None, "wall") if late else (0, None))
    elif entry == "capture":
        captured = stream_proc.capture(["child"], timeout=0.05)
        assert (captured.exit, captured.timed_out) == (124 if late else 0, late)
    else:
        assert stream_proc.run_inherited(["child"], timeout=0.05) == (124 if late else 0)
    assert child.waits
    assert all(0 <= duration <= min(0.02, 0.05 - start) for start, duration in child.waits)
    assert now[0] == pytest.approx(0.05 if late else exit_at + 0.011)


def test_a_newline_less_stream_is_emitted_in_capped_pieces() -> None:
    got: list[str] = []
    res = run(py("import sys; sys.stdout.write('x' * 10000)"), on_stdout=got.append, max_line=1000)
    assert res.returncode == 0
    assert [len(piece) for piece in got] == [1000] * 10
    assert "".join(got) == "x" * 10000
    assert res.split_lines == 10


def test_a_long_line_with_a_newline_keeps_every_byte_and_the_newline_last() -> None:
    got: list[str] = []
    res = run(py("print('y' * 2500)"), on_stdout=got.append, max_line=1000)
    assert "".join(got) == "y" * 2500 + "\n"
    assert all(len(piece) <= 1000 for piece in got)
    assert got[-1].endswith("\n")
    assert res.split_lines == 2


def test_short_lines_are_untouched_and_not_counted() -> None:
    got: list[str] = []
    res = run(py("print('a'); print('b')"), on_stdout=got.append, max_line=1000)
    assert got == ["a\n", "b\n"]
    assert res.split_lines == 0


def test_no_piece_exceeds_the_cap_on_a_large_newline_less_stream() -> None:
    sizes: list[int] = []
    run(py("import sys; sys.stdout.write('z' * 3_000_000)"), on_stdout=lambda piece: sizes.append(len(piece)), max_line=65536)
    assert max(sizes) <= 65536
    assert sum(sizes) == 3_000_000


def test_a_cap_below_one_is_refused() -> None:
    with pytest.raises(ValueError, match="max_line"):
        run(py("pass"), max_line=0)


def test_a_passed_descriptor_reaches_the_child_and_nothing_else_does() -> None:
    read_end, write_end = os.pipe()
    stray_read, stray_write = os.pipe()
    try:
        code = (
            f"import os; os.write({write_end}, b'kept')\n"
            f"try:\n    os.write({stray_write}, b'x')\nexcept OSError:\n    print('stray closed')"
        )
        lines: list[str] = []
        result = run([sys.executable, "-c", code], on_stdout=lines.append, pass_fds=[write_end], timeout=30)
        assert result.returncode == 0
        assert os.read(read_end, 10) == b"kept"
        assert lines == ["stray closed\n"]
    finally:
        for fd in (read_end, write_end, stray_read, stray_write):
            os.close(fd)


HOG = "import time\nb = bytearray(150 * 1024 * 1024)\nb[::4096] = b'x' * len(b[::4096])\nprint('held', flush=True)\ntime.sleep(60)\n"


@needs_proc
def test_a_tree_over_max_rss_is_stopped_and_reported_as_rss() -> None:
    res = run(py(HOG), timeout=60, max_rss=50 * 1024 * 1024)
    assert res.timed_out == "rss"
    assert res.secs < 30
    assert not stream_proc.group_alive(res.pgid)


@needs_proc
def test_a_tree_under_max_rss_runs_to_its_end() -> None:
    res = run(py("import time\ntime.sleep(0.5)"), timeout=60, max_rss=2 * 1024**3)
    assert (res.returncode, res.timed_out) == (0, None)


@needs_proc
def test_the_cap_counts_a_descendant() -> None:
    code = f"import subprocess, sys\nsubprocess.run([sys.executable, '-c', {HOG!r}])"
    res = run(py(code), timeout=60, max_rss=50 * 1024 * 1024)
    assert res.timed_out == "rss"


def test_tree_rss_of_this_process_is_its_own_resident_set() -> None:
    if not proctable.has_table():
        pytest.skip("needs a process table")
    assert proctable.tree_rss(os.getpid()) > 0


@pytest.mark.parametrize("limit", ["rss", "stall"])
def test_limits_without_a_process_table_require_evidence(monkeypatch: pytest.MonkeyPatch, limit: str) -> None:
    monkeypatch.setattr(proctable, "has_table", lambda: False)
    if limit == "rss":
        with pytest.raises(stream_proc.StreamProcError):
            run(py("raise SystemExit(0)"), timeout=5, max_rss=1024)
    else:
        res = run(py("import time; time.sleep(30)"), stall=0.01, timeout=0.2, grace=0.1)
        assert res.timed_out == "wall"


def test_stdout_reaches_a_chunk_caller_before_its_line_ends(tmp_path: Path) -> None:
    heard = tmp_path / "heard"
    child = (
        "import pathlib, sys, threading\n"
        "sys.stdout.write('.')\n"
        "sys.stdout.flush()\n"
        f"while not pathlib.Path({str(heard)!r}).exists():\n"
        "    threading.Event().wait(0.05)\n"
    )
    chunks: list[bytes] = []

    def hear(chunk: bytes) -> None:
        chunks.append(chunk)
        heard.touch()

    res = run(py(child), on_stdout_chunk=hear, timeout=60)

    assert (res.returncode, b"".join(chunks)) == (0, b".")
