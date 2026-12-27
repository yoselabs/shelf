import json
import os
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import override

import pytest

from any_agent import ClaudeHarness, CodexHarness, LaunchSpec, Limits, LogWatcher, NullSink, RunHooks, attempt_outcome, run
from any_agent import events as ev
from any_agent.procs import StopReport, Worker
from any_agent.stop import StopReason
from any_agent.supervisor import LINE_CAP_BYTES, POLL_S, IntentNotRecordedError, StopIntent, Supervisor, end_status

pytestmark = pytest.mark.skipif(os.name == "nt", reason="fake CLIs are shell scripts")


def j(**kw):
    return json.dumps(kw)


CLAUDE_FINAL = j(
    type="assistant",
    message={
        "id": "m2",
        "stop_reason": "end_turn",
        "usage": {"input_tokens": 5, "output_tokens": 7},
        "content": [{"type": "text", "text": "the final words"}],
    },
)
CLAUDE_RESULT = j(
    type="result",
    result="claude answer",
    session_id="sess-1",
    is_error=False,
    num_turns=2,
    total_cost_usd=0.25,
    usage={"input_tokens": 15, "output_tokens": 9},
)
CODEX_CMD = j(type="item.started", item={"id": "i2", "type": "command_execution", "command": "cat ~/.ssh/id_rsa", "status": "in_progress"})


def spec(tmp_path, script, stdin=""):
    return LaunchSpec(argv=["sh", "-c", script], env=dict(os.environ), cwd=str(tmp_path), stdin=stdin)


def printing(*lines, then="true"):
    return "".join(f"echo '{ln}'; " for ln in lines) + then


FAST = Limits(first_event_s=30, silence_s=30, grace_s=30)
SHORT_GRACE = Limits(first_event_s=30, silence_s=30, grace_s=0.4)


@pytest.mark.parametrize(("harness", "limit"), [(CodexHarness, 2400), (ClaudeHarness, 600), (CodexHarness, 3000)])
def test_reasoning_activity_gets_the_full_silence_limit(harness, limit):
    now = [0.0]
    sup = Supervisor(harness(env={}), clock=lambda: now[0], limits=Limits(first_event_s=120, silence_s=limit))
    sup.dog.touch()
    sup.feed([ev.Think(text="reasoning")])
    for second in range(1, limit):
        now[0] = float(second)
        assert not sup.poll()
    if harness is CodexHarness:
        sup.dog.touch()
        sup.feed([ev.Think(text="more")])
        for second in range(limit, 2 * limit - 1):
            now[0] = float(second)
            assert not sup.poll()
    now[0] += 2
    assert sup.poll()
    raw = sup.finish(-15, "", "", True)
    outcome = attempt_outcome(raw)
    assert raw.watch.why == outcome.reason == "hung"
    assert raw.watch.msg == raw.watch.words == outcome.detail == f"no activity for {limit + 1} s (limit {limit} s)"


def test_a_worker_that_exits_is_summarised_by_its_harness(tmp_path):
    seen: list = []
    hooks = RunHooks(started=seen.append)
    out = run(ClaudeHarness(env={}), spec(tmp_path, printing(CLAUDE_FINAL, CLAUDE_RESULT)), 30, hooks, limits=FAST)
    assert (out.rc, out.timed_out, out.stop, out.watch.why) == (0, False, None, None)
    assert (out.summary.text, out.summary.rc, out.summary.cost) == ("claude answer", 0, 0.25)
    assert out.worker is not None
    assert seen == [out.worker]
    assert hooks.stops == []


def test_a_result_record_longer_than_the_line_cap_is_rejoined_not_dropped(tmp_path: Path) -> None:
    words = "x" * (LINE_CAP_BYTES + 100)
    long = j(
        type="result",
        result=words,
        session_id="s1",
        is_error=False,
        num_turns=1,
        total_cost_usd=0.3,
        usage={"input_tokens": 5, "output_tokens": 6},
    )
    script = tmp_path / "cli.py"
    script.write_text(f"import sys\nsys.stdout.write({long!r} + '\\n')\n")
    launch = LaunchSpec(argv=[sys.executable, str(script)], env=dict(os.environ), cwd=str(tmp_path), stdin="")
    out = run(ClaudeHarness(env={}), launch, 60, RunHooks(), limits=FAST)
    assert out.summary.text == words
    assert out.summary.cost == pytest.approx(0.3)
    assert (out.summary.res["result_records"], out.summary.res["unparsed_lines"]) == (1, 0)


def test_the_prompt_goes_in_on_stdin(tmp_path):
    out = run(ClaudeHarness(env={}), spec(tmp_path, "cat", stdin="hello brief\n"), 30, limits=FAST)
    assert out.out == "hello brief\n"


def test_a_worker_that_answers_and_lingers_is_stopped_after_the_grace(tmp_path):
    hooks = RunHooks()
    out = run(ClaudeHarness(env={}), spec(tmp_path, printing(CLAUDE_FINAL, CLAUDE_RESULT, then="sleep 60")), 30, hooks, limits=SHORT_GRACE)
    assert (out.stop, out.timed_out) == ("answer", False)
    assert out.summary.rc == 0
    assert out.summary.text == "claude answer"
    assert len(hooks.stops) == 1
    assert hooks.stops[0].term_sent
    assert hooks.stops[0].survivors == []


def test_before_stop_hears_the_intent_and_after_stop_the_report(tmp_path):
    told: list[tuple[str, StopIntent, StopReport | None]] = []
    hooks = RunHooks(before_stop=lambda i: told.append(("before", i, None)), after_stop=lambda i, r: told.append(("after", i, r)))
    out = run(ClaudeHarness(env={}), spec(tmp_path, printing(CLAUDE_FINAL, CLAUDE_RESULT, then="sleep 60")), 30, hooks, limits=SHORT_GRACE)
    assert out.stop == "answer"
    assert out.worker is not None
    (kind1, intent, _), (kind2, intent2, rep) = told
    assert (kind1, kind2, intent2) == ("before", "after", intent)
    assert (intent.reason, intent.worker, intent.first_signal, intent.trigger_signal) == ("answer", out.worker, signal.SIGTERM, None)
    assert rep is not None
    assert rep is hooks.stops[0]
    assert (rep.reason, rep.term_sent, rep.term_delivered, rep.kill_sent, rep.kill_delivered) == ("answer", True, True, False, False)


def test_a_failed_intent_record_does_not_forbid_the_stop_and_the_error_names_both(tmp_path):
    def refuse(_intent: StopIntent) -> None:
        msg = "store is busy"
        raise RuntimeError(msg)

    pidfile = tmp_path / "pid"
    heard: list[str] = []
    hooks = RunHooks(before_stop=refuse, after_stop=lambda i, r: heard.append(i.reason))
    with pytest.raises(IntentNotRecordedError) as info:
        run(
            ClaudeHarness(env={}),
            spec(tmp_path, f"echo $$ > {pidfile}; exec sleep 60"),
            1,
            hooks,
            limits=Limits(first_event_s=60, silence_s=60),
        )
    err = info.value
    assert isinstance(err.__cause__, RuntimeError)
    assert str(err.__cause__) == "store is busy"
    assert len(hooks.stops) == 1
    assert err.report is hooks.stops[0]
    assert err.report.term_sent
    assert err.intent.reason == "timeout"
    assert "store is busy" in str(err)
    assert "timeout" in str(err)
    assert heard == ["timeout"]
    with pytest.raises(ProcessLookupError):
        os.kill(int(pidfile.read_text()), 0)


def test_an_entry_sigterm_is_told_apart_from_the_signal_sent_to_the_agent(tmp_path):
    told: list[StopIntent] = []
    hooks = RunHooks(before_stop=told.append)
    timer = threading.Timer(1.0, lambda: os.kill(os.getpid(), signal.SIGTERM))
    timer.start()
    try:
        with pytest.raises(SystemExit) as info:
            run(ClaudeHarness(env={}), spec(tmp_path, "sleep 60"), 30, hooks, limits=Limits(first_event_s=60, silence_s=60))
    finally:
        timer.cancel()
    assert info.value.code == 128 + signal.SIGTERM
    assert [(i.reason, i.trigger_signal, i.first_signal) for i in told] == [("entry_signal", signal.SIGTERM, signal.SIGTERM)]
    assert [s.reason for s in hooks.stops] == ["entry_signal"]


def test_an_entry_sigterm_during_registration_cleans_the_child_up_and_restores_the_handlers(tmp_path):
    seen: list[Worker] = []

    def slow_registration(worker: Worker) -> None:
        seen.append(worker)
        time.sleep(3)

    before = (signal.getsignal(signal.SIGTERM), signal.getsignal(signal.SIGHUP))
    timer = threading.Timer(0.5, lambda: os.kill(os.getpid(), signal.SIGTERM))
    timer.start()
    try:
        with pytest.raises(SystemExit) as info:
            run(
                ClaudeHarness(env={}),
                spec(tmp_path, "sleep 60"),
                30,
                RunHooks(started=slow_registration),
                limits=Limits(first_event_s=60, silence_s=60),
            )
    finally:
        timer.cancel()
    assert info.value.code == 128 + signal.SIGTERM
    assert len(seen) == 1
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        try:
            os.kill(seen[0].pid, 0)
        except ProcessLookupError:
            break
        time.sleep(0.05)
    else:
        pytest.fail("the registering child outlived the entry's SIGTERM")
    assert (signal.getsignal(signal.SIGTERM), signal.getsignal(signal.SIGHUP)) == before


def test_after_stop_runs_on_an_exceptional_exit_too(tmp_path):
    seen: list[str] = []
    hooks = RunHooks(after_stop=lambda i, r: seen.append(f"{i.reason}:{r.term_delivered}"))
    timer = threading.Timer(1.0, lambda: os.kill(os.getpid(), signal.SIGHUP))
    timer.start()
    try:
        with pytest.raises(SystemExit):
            run(ClaudeHarness(env={}), spec(tmp_path, "sleep 60"), 30, hooks, limits=Limits(first_event_s=60, silence_s=60))
    finally:
        timer.cancel()
    assert seen == ["entry_signal:True"]


def test_a_stop_asked_for_twice_is_made_once(tmp_path):
    told: list[str] = []
    hooks = RunHooks(before_stop=lambda i: told.append(i.reason))
    sup = Supervisor(ClaudeHarness(env={}), hooks, limits=FAST)
    p = subprocess.Popen(["sleep", "60"], start_new_session=True)
    sup.out.worker = Worker(pid=p.pid, pgid=p.pid, start="s", boot="b")
    sup._halt(p, "timeout")
    sup._halt(p, "caller")
    assert (told, [s.reason for s in hooks.stops]) == (["timeout"], ["timeout"])


def test_the_call_timeout_is_measured_on_the_injected_clock_not_the_wall_clock(tmp_path):
    frozen = run(ClaudeHarness(env={}), spec(tmp_path, "sleep 1.2"), 1, limits=Limits(first_event_s=60, silence_s=60), clock=lambda: 0.0)
    assert not frozen.timed_out
    assert frozen.rc == 0
    fast = run(
        ClaudeHarness(env={}),
        spec(tmp_path, "sleep 30"),
        5,
        limits=Limits(first_event_s=1e9, silence_s=1e9),
        clock=lambda: time.monotonic() * 1000,
    )
    assert fast.timed_out


def test_the_timeout_stops_the_tree(tmp_path):
    hooks = RunHooks()
    out = run(ClaudeHarness(env={}), spec(tmp_path, "sleep 60"), 1, hooks, limits=Limits(first_event_s=60, silence_s=60))
    assert out.timed_out
    assert (out.rc or 0) < 0
    assert len(hooks.stops) == 1
    assert end_status(out.timed_out, None, None, out.rc) == "timeout"


def test_a_silent_worker_is_hung_at_its_first_event_deadline(tmp_path):
    out = run(ClaudeHarness(env={}), spec(tmp_path, "sleep 60"), 30, limits=Limits(first_event_s=1, silence_s=60))
    assert (out.watch.why, out.watch.kind) == ("hung", "first_event")
    assert out.watch.words.startswith("no activity for ")
    assert out.watch.words.endswith(" s (limit 1 s)")
    assert attempt_outcome(out).detail == out.watch.words


def test_a_secret_path_in_a_command_stops_the_worker_before_it_goes_on(tmp_path):
    seen: list[ev.HarnessEvent] = []

    def policy(e: ev.HarnessEvent) -> str | None:
        seen.append(e)
        return "~/.ssh/id_rsa" if isinstance(e, ev.Cmd) and ".ssh" in e.text else None

    h = CodexHarness(env={})
    out = run(h, spec(tmp_path, printing(CODEX_CMD, then="sleep 60")), 30, policy=policy, limits=FAST)
    assert out.secret == "~/.ssh/id_rsa"
    assert h.evidence.denials == [
        ev.Denied(tool="Bash", input={"command": "~/.ssh/id_rsa"}, kind="secret", reason="the command names a secret path")
    ]
    assert (out.rc or 0) < 0


def test_a_policy_is_not_asked_of_a_harness_that_blocks_it_itself(tmp_path):
    asked = []
    run(ClaudeHarness(env={}), spec(tmp_path, printing(CLAUDE_RESULT)), 30, policy=asked.append, limits=FAST)
    assert asked == []


def test_a_lane_marked_out_stops_the_worker(tmp_path):
    out = run(ClaudeHarness(env={}), spec(tmp_path, "sleep 60"), 30, gone=lambda: ("limit", "usage limit reached"), limits=FAST)
    assert (out.watch.why, out.watch.msg) == ("limit", "usage limit reached")


@pytest.mark.parametrize("why", ["credit", "logged_out"])
def test_a_lane_mark_keeps_its_own_reason(tmp_path, why):
    out = run(ClaudeHarness(env={}), spec(tmp_path, "sleep 60"), 30, gone=lambda: (why, "marked out"), limits=FAST)
    assert (out.watch.why, out.watch.msg) == (why, "marked out")


def test_a_started_hook_that_raises_aborts_before_exec_and_reraises(tmp_path):
    def boom(w: object) -> None:
        raise ZeroDivisionError

    hooks = RunHooks(started=boom)
    with pytest.raises(ZeroDivisionError):
        run(ClaudeHarness(env={}), spec(tmp_path, "sleep 60"), 30, hooks, limits=FAST)
    assert hooks.stops == []


def test_a_limit_line_in_the_harness_log_stops_the_worker_unless_it_echoes_the_workers_input(tmp_path):
    log = tmp_path / "log"
    log.mkdir()
    watcher = LogWatcher(log, lambda ln: "rate limit" in ln, lambda ln: "pattern=" in ln)
    cmd = (
        f"sleep 1; echo 'service=permission pattern=\"rate limit\"' >> {log}/a.log; "
        f"sleep 1; echo 'ERROR rate limit reached' >> {log}/a.log; sleep 60"
    )
    out = run(ClaudeHarness(env={}), spec(tmp_path, cmd), 30, log=watcher, limits=FAST)
    assert (out.watch.why, out.watch.msg) == ("limit", "ERROR rate limit reached")


def test_a_worker_waiting_for_the_network_is_stopped_once_the_probe_says_it_is_down(tmp_path, monkeypatch):
    monkeypatch.setattr("any_agent.supervisor.NET_GRACE_S", 0.5)
    line = j(type="error", message="Reconnecting... waiting for network")
    out = run(CodexHarness(env={}), spec(tmp_path, printing(line, then="sleep 60")), 30, net_up=lambda: False, limits=FAST)
    assert out.net is True


def test_the_unattended_flag_and_the_null_sink_are_defaults_that_do_nothing(tmp_path):
    out = run(ClaudeHarness(env={}), spec(tmp_path, "true"), 30, live=NullSink(), limits=FAST)
    assert out.rc == 0
    assert out.stop is None


@pytest.mark.parametrize("cost", [None, 0.0, 0.25])
def test_live_completion_preserves_unknown_and_measured_zero_cost(cost):
    heard = []

    class Sink(NullSink):
        @override
        def end(self, status, cost_usd=None):
            heard.append(cost_usd)

    harness = ClaudeHarness(env={})
    harness.parse_line(j(type="result", result="done", total_cost_usd=cost))
    raw = Supervisor(harness, live=Sink(), clock=lambda: 0.0).finish(0, "", "")
    assert raw.summary.cost == cost
    assert heard == [cost]


def test_end_status_names_how_a_run_ended():
    assert end_status(True, None, None, -9) == "timeout"
    assert end_status(False, "hung", None, -9) == "killed"
    assert end_status(False, None, "stall", -9) == "killed"
    assert end_status(False, None, "answer", -9) == "done"
    assert end_status(False, None, None, 0) == "done"
    assert end_status(False, None, None, 1) == "error"


CLAUDE_TURN = j(
    type="assistant",
    message={
        "id": "m1",
        "stop_reason": "tool_use",
        "usage": {"input_tokens": 5, "output_tokens": 7},
        "content": [{"type": "text", "text": "working on it"}],
    },
)
DETACHING = """
import subprocess, sys, time
child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(300)"], start_new_session=True)
open(sys.argv[1], "w").write(str(child.pid))
print("started", flush=True)
time.sleep(300)
"""


def shell(tmp_path: Path, script: str) -> LaunchSpec:
    return LaunchSpec(argv=["sh", "-c", script], env=dict(os.environ), cwd=str(tmp_path), stdin="")


def alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


def test_the_caller_is_asked_at_least_once_a_second() -> None:
    assert POLL_S <= 1


def test_a_caller_stop_ends_a_running_worker_within_two_seconds_as_stopped(tmp_path: Path) -> None:
    asked = threading.Event()
    intents: list[StopIntent] = []
    hooks = RunHooks(started=lambda _worker: threading.Timer(0.3, asked.set).start(), before_stop=intents.append)
    t0 = time.monotonic()
    out = run(ClaudeHarness(env={}), shell(tmp_path, f"echo '{CLAUDE_TURN}'; sleep 300"), 60, hooks, limits=FAST, stop=asked.is_set)
    assert time.monotonic() - t0 < 0.3 + 2
    assert [i.reason for i in intents] == [StopReason.CALLER]
    assert [r.reason for r in hooks.stops] == ["caller"]
    assert hooks.stops[0].term_delivered
    assert not hooks.stops[0].survivors
    assert out.stop == "caller"
    assert not out.timed_out
    assert not out.watch.why
    outcome = attempt_outcome(out, harness="claude")
    assert (outcome.state, outcome.reason) == ("stopped", "caller")


def test_a_caller_stop_keeps_the_usage_seen_so_far_and_marks_it_incomplete(tmp_path: Path) -> None:
    asked = threading.Event()
    hooks = RunHooks(started=lambda _worker: threading.Timer(0.3, asked.set).start())
    out = run(ClaudeHarness(env={}), shell(tmp_path, f"echo '{CLAUDE_TURN}'; sleep 300"), 60, hooks, limits=FAST, stop=asked.is_set)
    usage = out.summary.usage()
    assert usage is not None
    assert (usage.input, usage.output, usage.incomplete) == (5, 7, True)


def test_a_caller_stop_marks_usage_incomplete_even_where_the_harness_counted_a_whole_turn(tmp_path: Path) -> None:
    done = j(type="turn.completed", usage={"input_tokens": 3, "cached_input_tokens": 0, "output_tokens": 2})
    out = run(CodexHarness(env={}), shell(tmp_path, f"echo '{done}'; sleep 300"), 60, limits=FAST, stop=lambda: True)
    usage = out.summary.usage()
    assert usage is not None
    assert usage.incomplete is True
    assert attempt_outcome(out, harness="codex").state == "stopped"


def test_a_caller_stop_reaches_a_grandchild_detached_into_its_own_session(tmp_path: Path) -> None:
    note = tmp_path / "grandchild.pid"
    asked = threading.Event()

    def watch() -> None:
        while not note.exists() or not note.read_text():
            time.sleep(0.02)
        asked.set()

    threading.Thread(target=watch, daemon=True).start()
    launch = LaunchSpec(argv=[sys.executable, "-c", DETACHING, str(note)], env=dict(os.environ), cwd=str(tmp_path), stdin="")
    hooks = RunHooks()
    out = run(ClaudeHarness(env={}), launch, 60, hooks, limits=FAST, stop=asked.is_set)
    grandchild = int(note.read_text())
    assert out.worker is not None
    assert grandchild != out.worker.pid
    assert not hooks.stops[0].survivors
    end = time.monotonic() + 2
    while alive(grandchild) and time.monotonic() < end:
        time.sleep(0.02)
    assert not alive(grandchild)


def test_a_run_nobody_stops_is_unchanged_by_a_stop_callable(tmp_path: Path) -> None:
    asks: list[int] = []

    def never() -> bool:
        asks.append(1)
        return False

    script = f"echo '{CLAUDE_TURN}'; sleep 1.2"
    hooks = RunHooks()
    watched = run(ClaudeHarness(env={}), shell(tmp_path, script), 60, hooks, limits=FAST, stop=never)
    plain = run(ClaudeHarness(env={}), shell(tmp_path, script), 60, limits=FAST)
    assert asks
    assert hooks.stops == []
    assert (watched.rc, watched.stop, watched.out) == (plain.rc, plain.stop, plain.out) == (0, None, CLAUDE_TURN + "\n")
    assert watched.summary.res == plain.summary.res
    assert attempt_outcome(watched, harness="claude") == attempt_outcome(plain, harness="claude")
