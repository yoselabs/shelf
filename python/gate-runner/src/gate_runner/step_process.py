from __future__ import annotations

import threading
from dataclasses import dataclass
from typing import TYPE_CHECKING

import stream_proc

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping
    from pathlib import Path

TIMED_OUT = 124


@dataclass(frozen=True)
class StepInvocation:
    name: str
    log: Path
    runner: str
    cwd: Path | None
    env: Mapping[str, str]
    tty: int
    limit: float
    stop: threading.Event
    heard: Callable[[], None]


def run_step(call: StepInvocation) -> tuple[int, bool]:
    env = {**call.env, "GATE_STEP": call.name}
    writing = threading.Lock()
    with call.log.open("w", encoding="utf-8", errors="replace") as sink:  # lossy-ok: display

        def write(line: str) -> None:
            with writing:
                sink.write(line)
                sink.flush()
            call.heard()

        try:
            done = stream_proc.run(
                [call.runner, call.name],
                cwd=call.cwd,
                env=env,
                on_stdout=write,
                on_stderr=write,
                timeout=call.limit,
                stop=call.stop,
                pass_fds=(call.tty,),
            )
        except OSError as err:
            write(f"cannot run {call.runner}: {err}\n")
            return 127, False
        if done.timed_out == "wall":
            write(f"gate: {call.name} ran over its {call.limit:g}s limit; its process tree was stopped\n")
        if done.survivors:
            write(f"gate: {call.name}: processes left running after the stop: {' '.join(map(str, done.survivors))}\n")
        return _code(done), done.timed_out in {"stopped", "idle"}


def _code(done: stream_proc.Result) -> int:
    if done.timed_out == "wall":
        return TIMED_OUT
    if done.returncode is None:
        return 128 + (done.signal or 0)
    return done.returncode
