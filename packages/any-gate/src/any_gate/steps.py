"""The gate's steps at once: each into its own log, a failure shown the moment it lands, one line per step at the end.

A step is a recipe the runner (`just`) is asked to run by name; each name is a recipe, so the gate graph still reads its edges. Each runs
in a session of its own (`stream_proc.run`), so a step that hangs past `step_limit` has its whole process tree stopped, and a Ctrl-C stops
every tree instead of orphaning it. A step's output goes to its log. A notice it must show now (a test slot's "waiting") goes to the
terminal through the descriptor named in `GATE_NOTICE_FD`, which the runner passes on. A step that fails prints the head and the tail of
its log at once (10 + 10 lines, each cut at 200 characters) and the path of its log in the run's folder (`any_gate.runlog`), while the
others keep running (the default: a fix-one-rerun-find-the-next loop costs more than the seconds saved); with a `halt` event
(`--fail-fast`) the first failure stops the others' trees, and those steps are reported "not judged", never as passed.

While the steps run, one line each as it starts, is skipped, passes or fails, and a heartbeat line for a step silent for `heartbeat`
seconds (`gate NAME: running | skipped (why) | pass Ns | FAIL (exit N) Ns | still running Ns, last output Ns ago | log PATH`).

Log-driven output, terse: a header `gate base=<ref> files=N: <steps>`, then after the steps one line per step, `ok|WARN|FAIL|stop NAME Ns |
<why it ran> | <the step's own note>`, a skipped step as `skipped NAME: <why>` (the prefix other tools scan for), and a footer
`gate FAIL a b | 4 ok 1 skipped | 41s`. A step reports what it did with `note("2/41 suites")` (one `gate-note: ` line in its log; the last
one counts); a step the gate said to run whose note starts `0 ` did nothing and is a WARN. A step over its budget is marked `⚠ over Ns`.
"""

from __future__ import annotations

import os
import sys
import tempfile
import threading
import time
from contextlib import nullcontext
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING

import stream_proc

from any_gate import changed
from any_gate import opens as step_opens
from any_gate.errors import StoppedError
from any_gate.notice import announce
from any_gate.recap import recap

if TYPE_CHECKING:
    from collections.abc import Callable, Collection, Mapping, Sequence
    from contextlib import AbstractContextManager

STEP_BUDGET = 60.0
GATE_BUDGET = 180.0
STEP_LIMIT = 3600.0  # seconds before a step's tree is stopped: a hang guard (no repository has CI to kill it), not a budget
SKIPPED = "skipped "
NOTE = "gate-note: "
SHOWN_HEAD = 10
SHOWN_TAIL = 10
LINE_CAP = 200
TIMED_OUT = 124  # a step stopped at its limit
INFRASTRUCTURE = 70  # the exit code of a gate whose own machinery failed, not a check (BSD EX_SOFTWARE)
INTERNAL = 70  # the gate itself failed while running a step (an unreadable log, a callback that raised): never a pass


@dataclass(frozen=True)
class Step:
    """How one step ended: exit code (127 when the runner could not start), whole seconds taken, and its log.

    `stopped` says the gate stopped it because another step failed under --fail-fast: it judged nothing. A flag, not an exit code: a
    recipe may itself exit with any number (docker and xargs exit 125).
    """

    name: str
    returncode: int
    seconds: int
    log: str
    stopped: bool = False
    log_path: str = ""  # a failed step's log, kept past the run (`<git-dir>/gate-logs/<step>.log`)


@dataclass(frozen=True)
class Report:
    """All steps, and the whole gate's whole seconds."""

    steps: tuple[Step, ...]
    total: int

    @property
    def failed(self) -> tuple[Step, ...]:
        return tuple(step for step in self.steps if step.returncode != 0 and not step.stopped)

    @property
    def not_judged(self) -> tuple[Step, ...]:
        return tuple(step for step in self.steps if step.stopped)


def note(text: str) -> None:
    """Say, in one line, what this step did (`note("2/41 suites")`): the gate prints it on the step's line; `0 ...` raises a WARN."""
    sys.stdout.write(f"{NOTE}{text}\n")
    sys.stdout.flush()


def _note_of(step: Step) -> str:
    found = [line[len(NOTE) :].strip() for line in step.log.splitlines() if line.startswith(NOTE)]
    return found[-1] if found else ""


def _run_step(
    name: str,
    log: Path,
    *,
    runner: str,
    cwd: Path | None,
    env: Mapping[str, str],
    tty: int,
    limit: float,
    stop: threading.Event,
    heard: Callable[[], None],
) -> tuple[int, bool]:
    """Run `runner name` in a session of its own into `log`; its exit code (see `_code`) and whether the gate stopped it."""
    writing = threading.Lock()  # stdout and stderr arrive from two reader threads
    with log.open("w", encoding="utf-8", errors="replace") as sink:  # lossy-ok: display: a step's log is shown, never stored or hashed

        def write(line: str) -> None:
            with writing:
                sink.write(line)
                sink.flush()  # a reader of the log (tail -f, an agent) sees the step's output while it runs
            heard()

        try:
            done = stream_proc.run(
                [runner, name], cwd=cwd, env=env, on_stdout=write, on_stderr=write, timeout=limit, stop=stop, pass_fds=(tty,)
            )
        except OSError as err:
            write(f"cannot run {runner}: {err}\n")
            return 127, False
        if done.timed_out == "wall":
            write(f"gate: {name} ran over its {limit:g}s limit; its process tree was stopped\n")
        if done.survivors:
            write(f"gate: {name}: processes left running after the stop: {' '.join(map(str, done.survivors))}\n")
        return _code(done), done.timed_out in ("stopped", "idle")


HEARTBEAT = 30.0  # seconds a running step may be silent before the gate says it is still running


class _Beat:
    """Says, per running step, that it is still running: after `every` seconds without output, then every `every` seconds."""

    def __init__(self, every: float, say: Callable[[str], None]) -> None:
        self.every, self.say = every, say
        self.lock = threading.Lock()
        self.live: dict[str, list[float]] = {}  # name -> [started, last output, last heartbeat]
        self.logs: dict[str, str] = {}

    def start(self, name: str, log: str) -> None:
        now = time.monotonic()
        with self.lock:
            self.live[name] = [now, now, now]
            self.logs[name] = log

    def heard(self, name: str) -> None:
        with self.lock:
            if name in self.live:
                self.live[name][1] = time.monotonic()

    def stop(self, name: str) -> None:
        with self.lock:
            self.live.pop(name, None)

    def due(self) -> list[str]:
        now, lines = time.monotonic(), list[str]()
        with self.lock:
            for name, (started, last, beat) in self.live.items():
                if now - max(last, beat) >= self.every:
                    self.live[name][2] = now
                    lines.append(
                        f"gate {name}: still running {now - started:.0f}s, last output {now - last:.0f}s ago | log {self.logs[name]}"
                    )
        return lines

    def loop(self, done: threading.Event) -> None:
        while not done.wait(max(0.05, min(1.0, self.every / 4))):
            for line in self.due():
                self.say(_cut(line))


@dataclass
class _Hooks:
    """What the gate hears and says while its steps run; each part optional."""

    progress: Callable[[str], None] | None = None
    started: Callable[[str], None] | None = None
    ended: Callable[[Step], None] | None = None
    on_done: Callable[[Step], None] | None = None
    labels: Mapping[str, str] | None = None
    saying: threading.Lock = field(default_factory=threading.Lock)
    heard: threading.Lock = field(default_factory=threading.Lock)

    def say(self, line: str) -> None:
        if self.progress is not None:
            with self.saying:
                self.progress(_cut(line))

    def skipped(self, name: str, shown: str, line: str) -> Step:
        """A step that is never started: a pass whose log is the reason; says so and tells `ended`."""
        step = Step(name, 0, 0, line + "\n")
        self.say(f"gate {shown}: skipped ({line.removeprefix(SKIPPED).removeprefix(f'{name}: ')})")
        if self.ended is not None:
            self.ended(step)
        return step

    def finish(self, step: Step, shown: str, halt: threading.Event | None) -> None:
        """A step ended (any way): say so, tell `ended`, and for a failure stop the others (fail-fast) and tell `on_done`."""
        verdict = "stop" if step.stopped else ("pass" if step.returncode == 0 else f"FAIL (exit {step.returncode})")
        self.say(f"gate {shown}: {verdict} {step.seconds}s")
        if self.ended is not None:
            self.ended(step)
        if step.returncode == 0 or step.stopped:
            return
        if halt is not None:
            halt.set()
        if self.on_done is not None:
            with self.heard:
                self.on_done(step)


def run_steps(
    names: Sequence[str],
    *,
    env: Mapping[str, str],
    runner: str = "just",
    cwd: Path | None = None,
    terminal: int | None = None,
    skip: Mapping[str, str] | None = None,
    step_limit: float = STEP_LIMIT,
    halt: threading.Event | None = None,
    on_done: Callable[[Step], None] | None = None,
    opens: Path | None = None,
    logs: Path | None = None,
    progress: Callable[[str], None] | None = None,
    heartbeat: float = HEARTBEAT,
    started: Callable[[str], None] | None = None,
    ended: Callable[[Step], None] | None = None,
    labels: Mapping[str, str] | None = None,
    heavy: Collection[str] = (),
    slot: Callable[[str, threading.Event], AbstractContextManager[dict[str, str]]] | None = None,
) -> Report:
    """Run `runner NAME` for every name at once in `env`; `terminal` is the descriptor notices go to (default: a copy of stderr).

    A name in `skip` is never started: its step is a pass whose log is the reason (a `skipped ...` line). `on_done` hears each step
    that failed, the moment it ends (under a lock: one call at a time). A step over `step_limit` seconds has its tree stopped (exit 124).
    With `opens` (a folder) every step runs with the open counter of `any_gate.opens` and writes its counts there.
    With a `halt` event the first failure sets it and every running step's tree is stopped (fail-fast); without one the others finish.

    Each step's log is `<logs>/<name>.log`, written as the step runs and kept (default: a scratch folder, gone after the run).
    `progress` hears one line per step as it starts, is skipped, passes or fails, and, every `heartbeat` seconds (0: never), one for
    a step that has been silent that long. `started` and `ended` hear each step (a skipped one too) as it begins and ends.
    A step named in `heavy` runs inside `slot(name, stop)` (a context manager yielding extra environment; see `gate_lease.heavy_slot`):
    it waits there for a free slot, and a gate stopped meanwhile ends it as "not judged" without starting it.
    """
    own = terminal is None
    tty = os.dup(2) if own else terminal
    child_env = announce(env, tty)
    results: dict[str, Step] = {}
    skipped = dict(skip or {})
    began = time.monotonic()
    stopper = halt if halt is not None else threading.Event()  # a Ctrl-C sets it too, so every gate stops its trees
    hooks = _Hooks(progress, started, ended, on_done, labels)
    beat = _Beat(heartbeat, progress) if progress is not None and heartbeat > 0 else None

    with tempfile.TemporaryDirectory() as scratch:
        folder = logs if logs is not None else Path(scratch)

        def one(name: str) -> None:
            shown = _label(labels, name)
            if hooks.started is not None:
                hooks.started(name)
            if name in skipped:
                results[name] = hooks.skipped(name, shown, skipped[name])
                return
            began_step = time.monotonic()
            log = folder / f"{name}.log"
            try:
                with slot(name, stopper) if slot is not None and name in heavy else nullcontext(dict[str, str]()) as extra:
                    hooks.say(f"gate {shown}: running")
                    if beat is not None:
                        beat.start(shown, str(log))
                    code, stopped = _run_step(
                        name,
                        log,
                        runner=runner,
                        cwd=cwd,
                        env=step_opens.env_for(name, opens, {**child_env, **extra}) if opens is not None else {**child_env, **extra},
                        tty=tty,
                        limit=step_limit,
                        stop=stopper,
                        heard=(lambda: beat.heard(shown)) if beat is not None else (lambda: None),
                    )
                text = log.read_text(errors="replace")  # lossy-ok: display
                step = Step(name, code, int(time.monotonic() - began_step), text, stopped, str(log) if logs is not None else "")
            except StoppedError:  # stopped while queued for a heavy slot: it never ran, so it judged nothing
                step = Step(name, 143, int(time.monotonic() - began_step), "gate: stopped while waiting for a heavy slot\n", stopped=True)
            except Exception as err:  # noqa: BLE001 -- the gate's own failure becomes a failed step: a lost step must never read as a pass
                step = Step(name, INTERNAL, int(time.monotonic() - began_step), f"gate: internal error running {name}: {err!r}\n")
            if beat is not None:
                beat.stop(shown)
            results[name] = step
            hooks.finish(step, shown, halt)

        done = threading.Event()
        if beat is not None:
            threading.Thread(target=beat.loop, args=(done,), daemon=True).start()
        try:
            _run_threads(names, one, stopper)
        finally:
            done.set()
    if own:
        os.close(tty)
    return Report(tuple(results[name] for name in names), int(time.monotonic() - began))


def _run_threads(names: Sequence[str], one: Callable[[str], None], stopper: threading.Event) -> None:
    """Run `one(name)` in a thread per name and wait for all; on Ctrl-C, SIGTERM or a failed start set `stopper`, wait for every
    step that started to end, re-raise."""
    ended: list[threading.Event] = []

    def worker(name: str, flag: threading.Event) -> None:
        try:
            one(name)
        finally:
            flag.set()

    threads: list[threading.Thread] = []
    try:
        for name in names:
            flag = threading.Event()
            thread = threading.Thread(target=worker, args=(name, flag))
            thread.start()  # only a started thread gets waited for: its flag is registered after
            threads.append(thread)
            ended.append(flag)
        for thread in threads:
            thread.join()
    except BaseException:
        stopper.set()  # each step runs in a session of its own: the terminal's Ctrl-C does not reach them, so stop their trees
        for flag in ended:  # not join()/is_alive(): a join the signal interrupted reports its thread over while it still runs
            while not flag.wait(0.5):
                pass
        raise


def _code(done: stream_proc.Result) -> int:
    """The step's exit code: 124 at its limit, 128 + signal for a killed child (a stop by the gate reads as one)."""
    if done.timed_out == "wall":
        return TIMED_OUT
    if done.returncode is None:
        return 128 + (done.signal or 0)
    return done.returncode


FAILED_LOG_LINES = SHOWN_HEAD + SHOWN_TAIL  # lines of one failed step's log the gate prints: the head and the tail, the rest is in the log


def _cut(line: str) -> str:
    return line if len(line) <= LINE_CAP else line[: LINE_CAP - 1] + "…"


def _label(labels: Mapping[str, str] | None, name: str) -> str:
    """What the gate prints for a step: its label (`backend:lint`) when it has one, else its name. Files and recipes keep the name."""
    return (labels or {}).get(name, name)


def _skipped(line: str, name: str, labels: Mapping[str, str] | None) -> str:
    """A step's own `skipped ...` line, naming the step by its label: `skipped NAME: why` keeps its why, other text follows the label."""
    label = _label(labels, name)
    if label == name:
        return line
    rest = line.removeprefix(SKIPPED)
    return f"{SKIPPED}{label}{rest.removeprefix(name)}" if rest.startswith(f"{name}:") else f"{SKIPPED}{label}: {rest}"


def failure_lines(step: Step, labels: Mapping[str, str] | None = None) -> list[str]:
    """What a failed step shows: its name and seconds, the first 10 and last 10 lines of its log, and where the whole log is."""
    log = [_cut(line) for line in step.log.rstrip("\n").splitlines()]
    lines = [f"--- {_label(labels, step.name)} ✗ {step.seconds}s"]
    if len(log) <= SHOWN_HEAD + SHOWN_TAIL:
        lines += log
    else:
        hidden = len(log) - SHOWN_HEAD - SHOWN_TAIL
        lines += [*log[:SHOWN_HEAD], f"... {hidden} more lines ...", *log[-SHOWN_TAIL:]]
    lines.append(f"log: {step.log_path}" if step.log_path else f"log: `just {step.name}` prints it again")
    return lines


def _reason(why: str, name: str) -> str:
    """The text after `run NAME: ` of an inputs reason."""
    return why.removeprefix(f"run {name}: ")


def _status(step: Step, why: str) -> str:
    if step.stopped:
        return "stop"
    if step.returncode != 0:
        return "FAIL"
    if why.startswith("run ") and _note_of(step).split(" ", 1)[0] == "0":
        return "WARN"  # the gate said run and the step did nothing: a green that judged nothing
    return "ok"


def recordable(step: Step) -> bool:
    """Whether a step's pass is proof: it ran (not skipped), exited 0, was not stopped, and did not note `0 ...` (it judged something)."""
    if step.returncode != 0 or step.stopped or any(line.startswith(SKIPPED) for line in step.log.splitlines()):
        return False
    return _note_of(step).split(" ", 1)[0] != "0"


def render(
    report: Report,
    *,
    step_budget: float,
    gate_budget: float,
    shown: Collection[str] = (),
    why: Mapping[str, str] | None = None,
    labels: Mapping[str, str] | None = None,
) -> list[str]:
    """The lines the gate prints after its steps: one per step (a skipped one as its `skipped ...` line), the logs of failures not
    already `shown`, the budget warnings and the footer."""
    why = why or {}
    lines: list[str] = []
    counts = {"ok": 0, "skipped": 0, "WARN": 0, "FAIL": 0, "stop": 0}
    for step in report.steps:
        skip = next((line for line in step.log.splitlines() if line.startswith(SKIPPED)), None)
        if skip is not None and step.returncode == 0:
            lines.append(_cut(_skipped(skip, step.name, labels)))
            counts["skipped"] += 1
            continue
        status = _status(step, why.get(step.name, ""))
        counts[status] += 1
        over = f" ⚠ over {step_budget:g}s" if step.seconds > step_budget else ""
        parts = [_reason(why.get(step.name, ""), step.name), _note_of(step)]
        if status == "FAIL":
            parts.append(f"log {step.log_path}" if step.log_path else "")
        detail = " | ".join(p for p in parts if p)
        lines.append(_cut(f"{status:<4} {_label(labels, step.name)} {step.seconds}s{over}" + (f" | {detail}" if detail else "")))
    for step in report.failed:
        if step.name not in shown:
            lines += failure_lines(step, labels)
    if report.total > gate_budget:
        lines.append(f"gate: ⚠ {report.total}s is over the {gate_budget:g}s gate budget: find the slow step above")
    if report.not_judged:
        lines.append(
            "gate: not judged (stopped by --fail-fast, run without it to see them): "
            + " ".join(_label(labels, s.name) for s in report.not_judged)
        )
    verdict = (
        "FAIL " + " ".join(_label(labels, step.name) for step in report.failed)
        if report.failed
        else ("STOPPED" if report.not_judged else "ok")
    )
    tally = " ".join(f"{n} {k}" for k, n in counts.items() if n)
    lines.append(f"gate {verdict} | {tally} | {report.total}s")
    lines += recap(report.failed, labels)
    return lines


def header(repo: Path, names: Sequence[str], why: Mapping[str, str] | None = None, labels: Mapping[str, str] | None = None) -> str:
    """`gate base=<sha> files=N: a b c`: what the change set was measured against, so a gate that judged nothing shows `base=NONE`.

    Asks git again (4 calls): the reasons in `why` were computed by `inputs.explain`, which does not hand its change set on. `--all`
    asks nothing."""
    if why and all(text.endswith("--all") for text in why.values()):
        return f"gate base=- files=all: {' '.join(_label(labels, n) for n in names)}"
    start = changed.base(repo)
    moved = changed.changed(repo) if start else None
    where = f"base={start[:7]} files={len(moved)}" if start and moved is not None else "base=NONE files=all"
    return f"gate {where}: {' '.join(_label(labels, n) for n in names)}"


def run_and_report(
    names: Sequence[str],
    *,
    env: Mapping[str, str],
    runner: str,
    step_budget: float,
    gate_budget: float,
    say: Callable[[str], None],
    cwd: Path | None = None,
    skip: Mapping[str, str] | None = None,
    step_limit: float = STEP_LIMIT,
    halt: threading.Event | None = None,
    opens: Path | None = None,
    why: Mapping[str, str] | None = None,
    finished: Callable[[Report], None] | None = None,
    labels: Mapping[str, str] | None = None,
    hook: Path | None = None,
    logs: Path | None = None,
    heartbeat: float = HEARTBEAT,
    started: Callable[[str], None] | None = None,
    ended: Callable[[Step], None] | None = None,
    heavy: Collection[str] = (),
    slot: Callable[[str, threading.Event], AbstractContextManager[dict[str, str]]] | None = None,
) -> int:
    """Run the steps, say each step as it starts, passes, fails or is skipped, each failure as it lands and the rest after; the code:
    0 when every step passed, 70 when the gate itself failed (every failure an internal error), else 1.

    `why` maps a step to the one line saying why it runs (`run test: no receipt for 1a2b3c4d`), shown on the step's line. `finished` hears
    the report once every step ended (never after a Ctrl-C or a signal): the gate leaves its receipts there.
    `labels` maps a step to the name the gate prints for it (`backend:lint`, the project and the step); recipes and log files keep the name.

    With a `hook` folder (made by `opens.prepare`) the hook runs but nothing is printed (`reads` reads it afterwards).
    With an `opens` folder (made by `opens.prepare`) each step's file opens and process starts are counted and printed last.
    """
    say(header(cwd or Path.cwd(), names, why, labels))
    shown: list[str] = []

    def land(step: Step) -> None:
        shown.append(step.name)
        for line in failure_lines(step, labels):
            say(line)

    report = run_steps(
        names,
        env=env,
        runner=runner,
        cwd=cwd,
        skip=skip,
        step_limit=step_limit,
        halt=halt,
        on_done=land,
        opens=opens or hook,
        logs=logs,
        progress=say,
        heartbeat=heartbeat,
        started=started,
        ended=ended,
        labels=labels,
        heavy=heavy,
        slot=slot,
    )
    if finished is not None:
        finished(report)
    for line in render(report, step_budget=step_budget, gate_budget=gate_budget, shown=shown, why=why, labels=labels):
        say(line)
    if opens is not None:
        for line in step_opens.lines(step_opens.collect(opens, names)):
            say(line)
    if report.failed and all(step.returncode == INTERNAL for step in report.failed):
        return INFRASTRUCTURE
    return 1 if report.failed or report.not_judged else 0
