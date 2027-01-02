from __future__ import annotations

import os
import tempfile
import threading
import time
from contextlib import nullcontext
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import TYPE_CHECKING

from gate_runner import opens as step_opens
from gate_runner import plan
from gate_runner.errors import StoppedError
from gate_runner.execution import Execution
from gate_runner.heartbeat import HEARTBEAT, Beat, cut
from gate_runner.pool_claims import cpu_activity
from gate_runner.run_memory import RunMemory, memory_notice
from gate_runner.step_attempt import StepAttempts
from gate_runner.step_env import child_env as _child_env
from gate_runner.step_process import StepInvocation
from gate_runner.step_render import SKIPPED, RenderStyle, ReportDelivery, failure_lines, header, label, note, recordable, seconds_line
from gate_runner.step_render import render as render_report
from gate_runner.step_types import Report, Step
from gate_runner.test_cancellation import TestCancellation

if TYPE_CHECKING:
    from collections.abc import Callable, Collection, Mapping, Sequence
    from contextlib import AbstractContextManager

__all__ = ["Report", "Step", "failure_lines", "header", "note", "recordable", "render", "run_and_report", "run_steps", "seconds_line"]

STEP_BUDGET = 60.0
STEP_LIMIT = 3600.0
INFRASTRUCTURE = 70
INTERNAL = 70


@dataclass
class _Hooks:
    progress: Callable[[str], None] | None = None
    started: Callable[[str], None] | None = None
    launched: Callable[[str], None] | None = None
    ended: Callable[[Step], None] | None = None
    on_done: Callable[[Step], None] | None = None
    labels: Mapping[str, str] | None = None
    beat: Beat | None = None
    halt: threading.Event | None = None
    logs: Path | None = None
    opens: Path | None = None
    saying: threading.Lock = field(default_factory=threading.Lock)
    heard: threading.Lock = field(default_factory=threading.Lock)

    def begin(self, name: str) -> None:
        if self.started is not None:
            self.started(name)

    def launch(self, name: str, shown: str, log: Path, beat: Beat | None) -> None:
        self.say(f"gate {shown}: running")
        if self.launched is not None:
            self.launched(name)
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
    launched: Callable[[str], None] | None = None,
    ended: Callable[[Step], None] | None = None,
    labels: Mapping[str, str] | None = None,
    heavy: Collection[str] = (),
    test_steps: Collection[str] = (),
    static_steps: Collection[str] = (),
    slot: Callable[[str, threading.Event], AbstractContextManager[dict[str, str]]] | None = None,
    activity: Callable[[Path], float] = cpu_activity,
    memory_say: Callable[[str], None] = memory_notice,
    execution: Execution | None = None,
) -> Report:
    execution = execution if execution is not None else Execution()
    tty = os.dup(2) if terminal is None else terminal
    results: dict[str, Step] = {}
    began = time.monotonic()
    hooks = _Hooks(progress, started, launched, ended, on_done, labels, logs=logs, opens=opens)
    beat = Beat(heartbeat, progress) if progress is not None and heartbeat > 0 else None
    hooks.beat, hooks.halt = beat, halt

    with tempfile.TemporaryDirectory() as scratch:
        attempts = StepAttempts(
            _child_env(env, tty, scratch, activity, hooks.say),
            Path(scratch),
            execution,
            memory_say,
            TestCancellation(halt if halt is not None else threading.Event(), test_steps, static_steps),
        )
        folder = logs if logs is not None else Path(scratch)
        checks = threading.BoundedSemaphore(plan.workers(len(names), execution.resources(), per_worker_tests=1))

        def one(name: str) -> None:
            shown = label(labels, name)
            hooks.begin(name)
            if skip is not None and name in skip:
                results[name] = hooks.skipped(name, shown, skip[name])
                return
            call = StepInvocation(
                name,
                folder / f"{name}.log",
                runner,
                cwd,
                attempts.memory.env,
                tty,
                step_limit,
                attempts.cancellation.for_step(name),
                (lambda: beat.heard(shown)) if beat is not None else (lambda: None),
            )

            def resource() -> AbstractContextManager[dict[str, str]]:
                return slot(name, call.stop) if slot is not None and name in heavy else nullcontext(dict[str, str]())

            with nullcontext() if name in test_steps else checks:
                results[name] = _invoke(call, hooks, attempts.cancellation, resource, execution)

        _run_measured(attempts.memory, beat, lambda: _run_threads(names, one, attempts.stop))
        active = [name for name in names if skip is None or name not in skip]
        if attempts.retry(active):
            attempts.serial(len(active))
            results = {name: step for name, step in results.items() if name not in active}
            _run_measured(attempts.memory, beat, lambda: _run_serial(active, one, attempts))
        attempts.cancellation.explain(results, folder, labels=labels, ended=hooks.ended, keep_logs=logs is not None)
        report = attempts.judged(Report(tuple(results[name] for name in names), int(time.monotonic() - began)))
        if attempts.memory.reason and hooks.ended is not None:
            for step in report.steps:
                hooks.ended(step)
    if terminal is None:
        os.close(tty)
    return report


def _run_measured(memory: RunMemory, beat: Beat | None, operation: Callable[[], None]) -> None:
    done = threading.Event()
    if beat is not None:
        threading.Thread(target=beat.loop, args=(done,), daemon=True).start()
    try:
        memory.run(operation)
    finally:
        done.set()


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


def _run_serial(names: Sequence[str], one: Callable[[str], None], attempts: StepAttempts) -> None:
    stopped = False
    for name in names:
        one(name)
        if attempts.memory.reason and not stopped:
            attempts.say(f"gate: {name} alone exceeded the run memory limit; run stopped")
            stopped = True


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
    launched: Callable[[str], None] | None = None,
    ended: Callable[[Step], None] | None = None,
    heavy: Collection[str] = (),
    test_steps: Collection[str] = (),
    static_steps: Collection[str] = (),
    slot: Callable[[str, threading.Event], AbstractContextManager[dict[str, str]]] | None = None,
    load: Callable[[], str] | None = None,
    outline: Callable[..., list[str]] | None = None,
    queued: float = 0.0,
    execution: Execution | None = None,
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
        launched=launched,
        ended=ended,
        labels=labels,
        heavy=heavy,
        test_steps=test_steps,
        static_steps=static_steps,
        slot=slot,
        memory_say=told,
        execution=execution,
    )
    report = replace(report, queued=round(queued))
    if finished is not None:
        finished(report)
    for line in ReportDelivery(step_budget, gate_budget, shown, why, labels, load, outline).lines(report):
        say(line)
    if opens is not None:
        for line in step_opens.lines(step_opens.collect(opens, names)):
            say(line)
    return _exit_code(report)


def _exit_code(report: Report) -> int:
    if report.failed and all(step.returncode == INTERNAL for step in report.failed):
        return INFRASTRUCTURE
    return 1 if report.failed or report.not_judged else 0


def _invoke(
    call: StepInvocation,
    hooks: _Hooks,
    cancellation: TestCancellation,
    resource: Callable[[], AbstractContextManager[dict[str, str]]],
    execution: Execution,
) -> Step:
    began = time.monotonic()
    shown = label(hooks.labels, call.name)
    try:
        cancellation.raise_if_stopped(stopped=call.stop.is_set())
        with resource() as extra:
            cancellation.raise_if_stopped(stopped=call.stop.is_set())
            hooks.launch(call.name, shown, call.log, hooks.beat)
            env = {**call.env, **extra}
            if hooks.opens is not None:
                env = step_opens.env_for(call.name, hooks.opens, env)
            code, stopped = execution.step(replace(call, env=env))
        text = call.log.read_text(errors="replace")  # lossy-ok: display
        step = Step(call.name, code, int(time.monotonic() - began), text, stopped, str(call.log) if hooks.logs is not None else "")
    except StoppedError:
        step = Step(call.name, 143, int(time.monotonic() - began), "gate: stopped while waiting for a heavy slot\n", stopped=True)
    except Exception as error:  # noqa: BLE001
        step = Step(call.name, INTERNAL, int(time.monotonic() - began), f"gate: internal error running {call.name}: {error!r}\n")
    cancellation.finished(step)
    hooks.finish(step, shown, hooks.halt, hooks.beat)
    return step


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
    return render_report(report, RenderStyle(step_budget, gate_budget, shown, why, labels, load))
