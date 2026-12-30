from __future__ import annotations

import os
import sys
import tempfile
import threading
import time
from contextlib import nullcontext
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import TYPE_CHECKING

import stream_proc

from gate_runner import changed
from gate_runner import opens as step_opens
from gate_runner.errors import StoppedError
from gate_runner.heartbeat import HEARTBEAT, Beat, cut
from gate_runner.pool_claims import cpu_activity
from gate_runner.recap import recap
from gate_runner.run_memory import RunMemory, memory_notice
from gate_runner.step_env import child_env as _child_env
from gate_runner.step_types import Report, Step
from gate_runner.test_cancellation import TestCancellation

if TYPE_CHECKING:
    from collections.abc import Callable, Collection, Mapping, Sequence
    from contextlib import AbstractContextManager

__all__ = ["Report", "Step", "failure_lines", "header", "note", "recordable", "render", "run_and_report", "run_steps", "seconds_line"]

STEP_BUDGET = 60.0
STEP_LIMIT = 3600.0
SKIPPED = "skipped "
NOTE = "gate-note: "
SHOWN_HEAD = 10
SHOWN_TAIL = 10
TIMED_OUT = 124
INFRASTRUCTURE = 70
INTERNAL = 70


def seconds_line(report: Report) -> str:
    return f"{report.total}s work, queued {report.queued}s" if report.queued else f"{report.total}s"


def note(text: str) -> None:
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
    env = {**env, "GATE_STEP": name}
    writing = threading.Lock()
    with log.open("w", encoding="utf-8", errors="replace") as sink:  # lossy-ok: display

        def write(line: str) -> None:
            with writing:
                sink.write(line)
                sink.flush()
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


@dataclass
class _Hooks:
    progress: Callable[[str], None] | None = None
    started: Callable[[str], None] | None = None
    ended: Callable[[Step], None] | None = None
    on_done: Callable[[Step], None] | None = None
    labels: Mapping[str, str] | None = None
    saying: threading.Lock = field(default_factory=threading.Lock)
    heard: threading.Lock = field(default_factory=threading.Lock)

    def begin(self, name: str) -> None:
        if self.started is not None:
            self.started(name)

    def launch(self, shown: str, log: Path, beat: Beat | None) -> None:
        self.say(f"gate {shown}: running")
        if beat is not None:
            beat.start(shown, str(log))

    def say(self, line: str) -> None:
        if self.progress is not None:
            with self.saying:
                self.progress(cut(line))

    def skipped(self, name: str, shown: str, line: str) -> Step:
        step = Step(name, 0, 0, line + "\n")
        self.say(f"gate {shown}: skipped ({line.removeprefix(SKIPPED).removeprefix(f'{name}: ')})")
        if self.ended is not None:
            self.ended(step)
        return step

    def judged(self, memory: RunMemory, report: Report) -> Report:
        report = memory.judged(report)
        if memory.reason and self.ended is not None:
            for step in report.steps:
                self.ended(step)
        return report

    def finish(self, step: Step, shown: str, halt: threading.Event | None, beat: Beat | None) -> None:
        if beat is not None:
            beat.stop(shown)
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
    test_steps: Collection[str] = (),
    static_steps: Collection[str] = (),
    slot: Callable[[str, threading.Event], AbstractContextManager[dict[str, str]]] | None = None,
    activity: Callable[[Path], float] = cpu_activity,
    memory_say: Callable[[str], None] = memory_notice,
) -> Report:
    own = terminal is None
    tty = os.dup(2) if own else terminal
    results: dict[str, Step] = {}
    began = time.monotonic()
    stopper = halt if halt is not None else threading.Event()
    hooks = _Hooks(progress, started, ended, on_done, labels)
    test_stop = TestCancellation(stopper, test_steps, static_steps)
    beat = Beat(heartbeat, progress) if progress is not None and heartbeat > 0 else None

    with tempfile.TemporaryDirectory() as scratch:
        child_env = _child_env(env, tty, scratch, activity, hooks.say)
        memory = RunMemory(stopper, memory_say, child_env)
        memory.prepare(Path(scratch) / "memory-stop")
        child_env = memory.env
        folder = logs if logs is not None else Path(scratch)

        def one(name: str) -> None:
            shown = _label(labels, name)
            hooks.begin(name)
            if skip is not None and name in skip:
                results[name] = hooks.skipped(name, shown, skip[name])
                return
            began_step = time.monotonic()
            log = folder / f"{name}.log"
            stop = test_stop.for_step(name)
            try:
                test_stop.raise_if_stopped(stopped=stop.is_set())
                with slot(name, stop) if slot is not None and name in heavy else nullcontext(dict[str, str]()) as extra:
                    test_stop.raise_if_stopped(stopped=stop.is_set())
                    hooks.launch(shown, log, beat)
                    code, stopped = _run_step(
                        name,
                        log,
                        runner=runner,
                        cwd=cwd,
                        env=step_opens.env_for(name, opens, {**child_env, **extra}) if opens is not None else {**child_env, **extra},
                        tty=tty,
                        limit=step_limit,
                        stop=stop,
                        heard=(lambda: beat.heard(shown)) if beat is not None else (lambda: None),
                    )
                text = log.read_text(errors="replace")  # lossy-ok: display
                step = Step(name, code, int(time.monotonic() - began_step), text, stopped, str(log) if logs is not None else "")
            except StoppedError:
                step = Step(name, 143, int(time.monotonic() - began_step), "gate: stopped while waiting for a heavy slot\n", stopped=True)
            except Exception as err:  # noqa: BLE001
                step = Step(name, INTERNAL, int(time.monotonic() - began_step), f"gate: internal error running {name}: {err!r}\n")
            results[name] = step
            test_stop.finished(step)
            hooks.finish(step, shown, halt, beat)

        done = _start_heartbeat(beat)
        try:
            with memory:
                _run_threads(names, one, stopper)
        finally:
            done.set()
        test_stop.explain(results, folder, labels=labels, ended=hooks.ended, keep_logs=logs is not None)
        report = hooks.judged(memory, Report(tuple(results[name] for name in names), int(time.monotonic() - began)))
    if own:
        os.close(tty)
    return report


def _start_heartbeat(beat: Beat | None) -> threading.Event:
    done = threading.Event()
    if beat is not None:
        threading.Thread(target=beat.loop, args=(done,), daemon=True).start()
    return done


def _run_threads(names: Sequence[str], one: Callable[[str], None], stopper: threading.Event) -> None:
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
            thread.start()
            threads.append(thread)
            ended.append(flag)
        for thread in threads:
            thread.join()
    except BaseException:
        stopper.set()
        for flag in ended:
            while not flag.wait(0.5):
                pass
        raise


def _code(done: stream_proc.Result) -> int:
    if done.timed_out == "wall":
        return TIMED_OUT
    if done.returncode is None:
        return 128 + (done.signal or 0)
    return done.returncode


FAILED_LOG_LINES = SHOWN_HEAD + SHOWN_TAIL


def _label(labels: Mapping[str, str] | None, name: str) -> str:
    return (labels or {}).get(name, name)


def _skipped(line: str, name: str, labels: Mapping[str, str] | None) -> str:
    label = _label(labels, name)
    if label == name:
        return line
    rest = line.removeprefix(SKIPPED)
    return f"{SKIPPED}{label}{rest.removeprefix(name)}" if rest.startswith(f"{name}:") else f"{SKIPPED}{label}: {rest}"


def failure_lines(step: Step, labels: Mapping[str, str] | None = None) -> list[str]:
    log = [cut(line) for line in step.log.rstrip("\n").splitlines()]
    lines = [f"--- {_label(labels, step.name)} ✗ {step.seconds}s"]
    if len(log) <= SHOWN_HEAD + SHOWN_TAIL:
        lines += log
    else:
        hidden = len(log) - SHOWN_HEAD - SHOWN_TAIL
        lines += [*log[:SHOWN_HEAD], f"... {hidden} more lines ...", *log[-SHOWN_TAIL:]]
    lines.append(f"log: {step.log_path}" if step.log_path else f"log: `just {step.name}` prints it again")
    return lines


def _reason(why: str, name: str) -> str:
    return why.removeprefix(f"run {name}: ")


def _status(step: Step, why: str) -> str:
    if step.stopped:
        return "stop"
    if step.returncode != 0:
        return "FAIL"
    if why.startswith("run ") and _note_of(step).split(" ", 1)[0] == "0":
        return "WARN"
    return "ok"


def recordable(step: Step) -> bool:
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
    load: str = "",
) -> list[str]:
    why = why or {}
    lines: list[str] = []
    counts = {"ok": 0, "skipped": 0, "WARN": 0, "FAIL": 0, "stop": 0}
    for step in report.steps:
        skip = next((line for line in step.log.splitlines() if line.startswith(SKIPPED)), None)
        if skip is not None and step.returncode == 0:
            lines.append(cut(_skipped(skip, step.name, labels)))
            counts["skipped"] += 1
            continue
        status = _status(step, why.get(step.name, ""))
        counts[status] += 1
        over = f" ⚠ over {step_budget:g}s" if step.seconds > step_budget else ""
        parts = [_reason(why.get(step.name, ""), step.name), _note_of(step)]
        if status == "FAIL":
            parts.append(f"log {step.log_path}" if step.log_path else "")
        detail = " | ".join(p for p in parts if p)
        lines.append(cut(f"{status:<4} {_label(labels, step.name)} {step.seconds}s{over}" + (f" | {detail}" if detail else "")))
    for step in report.failed:
        if step.name not in shown:
            lines += failure_lines(step, labels)
    if report.total > gate_budget:
        lines.append(
            f"gate: ⚠ {report.total}s is over the {gate_budget:g}s gate budget: find the slow step above{f' ({load})' if load else ''}"
        )
    for step in report.not_judged:
        if step.log.startswith("not run "):
            lines.append(step.log.splitlines()[0])
    if any(not step.log.startswith("not run ") for step in report.not_judged):
        lines.append(
            "gate: not judged (stopped by --fail-fast, run without it to see them): "
            + " ".join(_label(labels, s.name) for s in report.not_judged if not s.log.startswith("not run "))
        )
    verdict = (
        "FAIL " + " ".join(_label(labels, step.name) for step in report.failed)
        if report.failed
        else ("STOPPED" if report.not_judged else "ok")
    )
    return [
        *lines,
        f"gate {verdict} | {' '.join(f'{n} {k}' for k, n in counts.items() if n)} | {seconds_line(report)}",
        *recap(report.failed, labels),
    ]


def header(repo: Path, names: Sequence[str], why: Mapping[str, str] | None = None, labels: Mapping[str, str] | None = None) -> str:
    if why and all(text.endswith("--all") for text in why.values()):
        return f"gate base=- files=all: {' '.join(_label(labels, n) for n in names)}"
    start = changed.base(repo)
    moved = changed.changed_since(repo, start) if start else None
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
    test_steps: Collection[str] = (),
    static_steps: Collection[str] = (),
    slot: Callable[[str, threading.Event], AbstractContextManager[dict[str, str]]] | None = None,
    load: Callable[[], str] | None = None,
    outline: Callable[..., list[str]] | None = None,
    queued: float = 0.0,
) -> int:
    quiet = outline is not None
    if not quiet:
        say(header(cwd or Path.cwd(), names, why, labels))
    shown: list[str] = []
    telling = threading.Lock()

    def told(line: str) -> None:
        with telling:
            say(line)

    def land(step: Step) -> None:
        shown.append(step.name)
        if quiet:
            return
        with telling:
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
        progress=None if quiet else told,
        heartbeat=0 if quiet else heartbeat,
        started=started,
        ended=ended,
        labels=labels,
        heavy=heavy,
        test_steps=test_steps,
        static_steps=static_steps,
        slot=slot,
        memory_say=told,
    )
    report = replace(report, queued=round(queued))
    if finished is not None:
        finished(report)
    for line in (
        outline(report, why=why, labels=labels)
        if outline is not None
        else render(
            report, step_budget=step_budget, gate_budget=gate_budget, shown=shown, why=why, labels=labels, load=load() if load else ""
        )
    ):
        say(line)
    if opens is not None:
        for line in step_opens.lines(step_opens.collect(opens, names)):
            say(line)
    return _exit_code(report)


def _exit_code(report: Report) -> int:
    if report.failed and all(step.returncode == INTERNAL for step in report.failed):
        return INFRASTRUCTURE
    return 1 if report.failed or report.not_judged else 0
