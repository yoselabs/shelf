import contextlib
import os
import signal
import subprocess
import threading
import time
from collections.abc import Callable, Generator
from dataclasses import field
from pathlib import Path
from typing import Literal, Protocol

from stream_proc import Pump

from any_agent import events as ev
from any_agent import procs, watch
from any_agent._json import mutable
from any_agent.errors import AnyAgentError
from any_agent.problem import AttemptProblem
from any_agent.protocol import Harness, LaunchSpec, Summary
from any_agent.stop import StopIntent, StopReason
from any_agent.watch import Limits

__all__ = [
    "DRAIN_S",
    "LANE_GONE_EVERY",
    "LINE_CAP_BYTES",
    "NET_GRACE_S",
    "POLL_S",
    "AnyAgentError",
    "AttemptProblem",
    "EndStatus",
    "EntrySignal",
    "IntentNotRecordedError",
    "LaneGoneWatcher",
    "LiveSink",
    "LogWatcher",
    "NullSink",
    "ParentGone",
    "RunHooks",
    "RunOutcome",
    "Stop",
    "StopIntent",
    "Supervisor",
    "caller_cause",
    "end_status",
    "run",
]

LANE_GONE_EVERY = 10
NET_GRACE_S = 15
POLL_S = 0.5
LINE_CAP_BYTES = 16 << 20
DRAIN_S = 5


type EndStatus = Literal["done", "error", "killed", "timeout"]


class LiveSink(Protocol):
    def started(self, pid: int) -> None: ...

    def feed(self, e: ev.HarnessEvent) -> None: ...

    def poll(self, idle_s: float) -> None: ...

    def end(self, status: EndStatus, cost_usd: float | None = None) -> None: ...


class NullSink:
    def started(self, pid: int) -> None:
        pass

    def feed(self, e: ev.HarnessEvent) -> None:
        pass

    def poll(self, idle_s: float) -> None:
        pass

    def end(self, status: EndStatus, cost_usd: float | None = None) -> None:
        pass


def end_status(timed_out: bool, hung: str | None, stop: str | None, rc: int | None) -> EndStatus:
    if timed_out:
        return "timeout"
    if hung or stop == "stall":
        return "killed"
    return "done" if stop == "answer" or rc == 0 else "error"


@mutable
class RunHooks:
    started: Callable[[procs.Worker], None] | None = None
    ref: Callable[[str], None] | None = None
    beat: Callable[[float], None] | None = None
    idle_s: float | None = None
    unattended: bool = False
    stops: list[procs.StopReport] = field(default_factory=list)
    before_stop: Callable[[StopIntent], None] | None = None
    after_stop: Callable[[StopIntent, procs.StopReport], None] | None = None


class IntentNotRecordedError(AnyAgentError, RuntimeError):
    def __init__(self, intent: StopIntent, report: procs.StopReport, cause: BaseException) -> None:
        super().__init__(
            f"worker {intent.worker.pid} was stopped ({intent.reason}; term_sent={report.term_sent}, kill_sent={report.kill_sent}, "
            f"survivors={len(report.survivors)}) but its intent record failed: {cause!r}"
        )
        self.intent, self.report = intent, report


class EntrySignal(SystemExit):
    def __init__(self, signum: int) -> None:
        super().__init__(128 + signum)
        self.signum = signum


class ParentGone(SystemExit):
    def __init__(self) -> None:
        super().__init__(1)


def caller_cause(exc: BaseException) -> tuple[str, int | None]:
    if isinstance(exc, EntrySignal):
        return "entry_signal", exc.signum
    if isinstance(exc, KeyboardInterrupt):
        return "interrupt", signal.SIGINT
    if isinstance(exc, ParentGone):
        return "parent_gone", None
    return "caller", None


@mutable
class Stop:
    why: str | None = None
    msg: str = ""
    kind: str | None = None
    words: str = ""


@mutable
class RunOutcome:
    rc: int | None = None
    out: str = ""
    err: str = ""
    timed_out: bool = False
    stop: str | None = None
    watch: Stop = field(default_factory=Stop)
    secret: str | None = None
    net: bool = False
    summary: Summary = field(default_factory=Summary)
    stream_tail: list[str] = field(default_factory=list)
    worker: procs.Worker | None = None
    problems: tuple[AttemptProblem, ...] = ()


class LaneGoneWatcher:
    def __init__(self, gone: Callable[[], tuple[str, str] | None], every: float = LANE_GONE_EVERY) -> None:
        self.gone, self.every = gone, every
        self.last: float | None = None

    def poll(self) -> Stop | None:
        if self.last is not None and time.monotonic() - self.last < self.every:
            return None
        self.last = time.monotonic()
        mark = self.gone()
        return Stop(why=mark[0], msg=mark[1]) if mark is not None else None


class LogWatcher:
    def __init__(self, log_dir: Path, is_limit: Callable[[str], object], echoes: Callable[[str], bool]) -> None:
        self.dir, self.is_limit, self.echoes = log_dir, is_limit, echoes
        self.offs: dict[Path, int] = {}
        with contextlib.suppress(OSError):
            self.offs = {f: f.stat().st_size for f in log_dir.glob("*.log")}

    def poll(self) -> Stop | None:
        with contextlib.suppress(OSError):
            for f in sorted(self.dir.glob("*.log")):
                size, off = f.stat().st_size, self.offs.get(f, 0)
                if size > off:
                    with f.open("rb") as fh:
                        fh.seek(off)
                        # lossy-ok: parse
                        new = fh.read(size - off).decode("utf-8", "replace")
                    self.offs[f] = size
                    hit = next((ln for ln in new.splitlines() if self.is_limit(ln) and not self.echoes(ln)), None)
                    if hit:
                        return Stop(why="limit", msg=hit.strip())
        return None


class Supervisor:
    def __init__(
        self,
        harness: Harness,
        hooks: RunHooks | None = None,
        live: LiveSink | None = None,
        *,
        limits: Limits | None = None,
        gone: Callable[[], tuple[str, str] | None] | None = None,
        log: LogWatcher | None = None,
        policy: Callable[[ev.HarnessEvent], str | None] | None = None,
        net_up: Callable[[], bool] | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        lim, hooks = limits or harness.limits, hooks or RunHooks()
        self.hx, self.hooks, self.live, self.policy, self.net_up, self.clock = harness, hooks, live or NullSink(), policy, net_up, clock
        self.dog = watch.Watchdog(lim.first_event_s, lim.silence_s if hooks.idle_s is None else hooks.idle_s, clock=clock, beat=hooks.beat)
        self.turn = watch.Turn(lim.grace_s, clock=clock)
        self.gone = LaneGoneWatcher(gone) if gone else None
        self.log, self.lock, self.out = log, threading.RLock(), RunOutcome()
        self.now = Stop()
        self.asked = False
        self.stop_lock = threading.Lock()
        self.stopped: procs.StopReport | None = None
        self.failure: BaseException | None = None

    def feed(self, events: list[ev.HarnessEvent]) -> bool:
        stop = False
        with self.lock:
            self.turn.apply(events)
            for e in events:
                self.live.feed(e)
                if isinstance(e, ev.Started) and self.hooks.ref:
                    self.hooks.ref(e.ref)
                hit = self.policy(e) if self.policy and self.hx.secret_event and isinstance(e, self.hx.secret_event) else None
                if hit and not self.out.secret:
                    self.out.secret = hit
                    self.hx.evidence.denials.append(
                        ev.Denied(tool="Bash", input={"command": hit}, kind="secret", reason="the command names a secret path")
                    )
                    stop = True
        return stop

    def _on_out(self, line: str) -> bool:
        with self.lock:
            return self.feed(self.hx.parse_line(line))

    def _on_err(self, line: str) -> bool:
        with self.lock:
            return self.feed(self.hx.parse_log_line(line))

    def poll(self) -> bool:
        for w in (self.gone, self.log):
            s = w.poll() if w else None
            if s:
                self.now = s
                return True
        if self.dog.poll():
            detail = self.dog.describe()
            self.now = Stop(why="hung", kind=self.dog.why, msg=detail, words=detail)
            return True
        self.live.poll(self.dog.idle_s)
        verdict = self.turn.verdict(self.dog)
        if verdict:
            return True
        e = self.hx.evidence
        if e.net_at is not None and self.clock() - e.net_at >= NET_GRACE_S and self.net_up:
            e.net_at = None
            if not self.net_up():
                self.out.net = True
                return True
        return False

    def _line(self, sink: list[str], cb: Callable[[str], bool], p: subprocess.Popen[bytes], killed: list[int]) -> Callable[[bytes], None]:

        def on_line(raw: bytes) -> None:
            # lossy-ok: parse
            line = raw.decode("utf-8", "replace")
            sink.append(line)
            if cb(line):
                killed.append(1)
                self._halt(p, "secret")

        return on_line

    def _halt(self, p: subprocess.Popen[bytes], reason: str, trigger_signal: int | None = None) -> None:
        with self.stop_lock:
            if self.stopped is not None or self.failure is not None:
                return
            if self.out.worker is None:
                msg = "no worker to stop"
                raise RuntimeError(msg)
            intent = StopIntent(worker=self.out.worker, reason=StopReason(reason), trigger_signal=trigger_signal)
            write_error = self._try(self.hooks.before_stop, intent)
            rep = procs.kill_tree(p)
            rep.reason = reason
            self.hooks.stops.append(rep)
            self.stopped = rep
            after_error = self._try(self.hooks.after_stop, intent, rep)
            failure = self._stop_error(intent, rep, write_error, after_error)
            if failure is not None:
                self.failure = failure
                raise failure from write_error

    @staticmethod
    def _try(hook: Callable[..., None] | None, *args: object) -> BaseException | None:
        if hook is None:
            return None
        try:
            hook(*args)
        except BaseException as e:
            return e
        return None

    @staticmethod
    def _stop_error(
        intent: StopIntent, rep: procs.StopReport, write_error: BaseException | None, after_error: BaseException | None
    ) -> BaseException | None:
        if write_error is None:
            return after_error
        if not isinstance(write_error, Exception):
            return write_error
        error = IntentNotRecordedError(intent, rep, write_error)
        if after_error is not None:
            error.add_note(f"after_stop also failed: {after_error!r}")
        return error

    def _why(self) -> str:
        n = self.now
        if n.why == "hung":
            return f"hung:{n.kind}"
        return n.why or self.turn.stop or ("network" if self.out.net else "watchdog")

    def _stop(self, p: subprocess.Popen[bytes], killed: list[int], reason: str) -> None:
        killed.append(1)
        try:
            self._halt(p, reason)
        finally:
            p.wait()

    @contextlib.contextmanager
    def _entry_signals(self) -> Generator[None]:
        if threading.current_thread() is not threading.main_thread():
            yield
            return

        def bye(signum: int, frame: object) -> None:  # noqa: ARG001
            raise EntrySignal(signum)

        old = {g: signal.signal(g, bye) for g in (signal.SIGTERM, signal.SIGHUP)}
        try:
            yield
        finally:
            for g, h in old.items():
                signal.signal(g, h)

    def run(self, spec: LaunchSpec, timeout: float) -> RunOutcome:
        with self._entry_signals():
            return self._run(spec, timeout)

    def _run(self, spec: LaunchSpec, timeout: float) -> RunOutcome:
        def register(worker: procs.Worker) -> None:
            self.out.worker = worker
            if self.hooks.started:
                self.hooks.started(worker)
            self.live.started(worker.pid)

        p, worker = procs.spawn(spec.argv, spec.cwd, spec.env, registered=register)
        self.out.worker = worker
        out: list[str] = []
        err: list[str] = []
        killed: list[int] = []
        pump = Pump(
            p,
            on_stdout=self._line(out, self._on_out, p, killed),
            on_stderr=self._line(err, self._on_err, p, killed),
            stdin=spec.stdin.encode("utf-8"),
            touch=self.dog.touch,
            max_line=LINE_CAP_BYTES,
        )
        try:
            try:
                pump.start()
                self._wait(p, killed, timeout)
                pump.drain(DRAIN_S)
                pump.release()
                if self.failure is not None:
                    raise self.failure  # noqa: TRY301
                return self.finish(p.returncode, "".join(out), "".join(err), bool(killed))
            except BaseException as exc:
                try:
                    self._halt(p, *caller_cause(exc))
                finally:
                    p.wait()
                raise
        finally:
            pump.release()

    def _wait(self, p: subprocess.Popen[bytes], killed: list[int], timeout: float) -> None:
        ppid, end = os.getppid(), self.clock() + timeout if timeout else None

        while True:
            try:
                p.wait(timeout=POLL_S if end is None else max(0.01, min(POLL_S, end - self.clock())))
                break
            except subprocess.TimeoutExpired:
                if end is not None and self.clock() >= end:
                    self.out.timed_out = True
                    self._stop(p, killed, "timeout")
                    break
                if self.failure is not None:
                    raise self.failure from self.failure.__cause__
                if self.poll():
                    self._stop(p, killed, self._why())
                    break
                if self.hooks.unattended and os.getppid() != ppid:
                    raise ParentGone from None

    def finish(self, rc: int | None, out: str, err: str, killed: bool = False) -> RunOutcome:
        o = self.out
        if killed and rc == 0:
            rc = -signal.SIGKILL
        o.rc, o.out, o.err, o.stop, o.watch = rc, out, err, self.turn.stop, self.now
        try:
            o.summary = self.hx.summary(rc, out, err, self.turn.stop, o.timed_out)
        except Exception as exc:
            o.problems = (AttemptProblem(stage="summary", error=exc),)
            e = self.hx.evidence
            o.summary = Summary(
                context=e.context,
                rc=rc,
                stderr=err,
                tail=out,
                vendor=e.error,
                work=e.work,
                res={
                    "ref": e.ref,
                    "tokens": e.tokens,
                    "cumulative": e.cumulative,
                    "turns": e.turns,
                    "requests": e.requests,
                    "usage_incomplete": True,
                },
                model=e.model,
                harness_version=e.harness_version,
                harness=self.hx.kind,
                effort=e.effort,
                refusal=e.refusal,
            )
        if self.now.why or self.turn.stop or o.timed_out or o.problems:
            o.stream_tail = watch.tail(out)
        self.live.end(end_status(o.timed_out, self.now.why if self.now.why == "hung" else None, self.turn.stop, rc), o.summary.cost)
        return o


def run(
    harness: Harness,
    spec: LaunchSpec,
    timeout: float,
    hooks: RunHooks | None = None,
    *,
    live: LiveSink | None = None,
    limits: Limits | None = None,
    gone: Callable[[], tuple[str, str] | None] | None = None,
    log: LogWatcher | None = None,
    policy: Callable[[ev.HarnessEvent], str | None] | None = None,
    net_up: Callable[[], bool] | None = None,
    clock: Callable[[], float] = time.monotonic,
) -> RunOutcome:
    sup = Supervisor(harness, hooks, live, limits=limits, gone=gone, log=log, policy=policy, net_up=net_up, clock=clock)
    return sup.run(spec, timeout)
