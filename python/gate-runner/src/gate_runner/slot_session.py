from __future__ import annotations

import os
import signal
import threading
from contextlib import ExitStack, contextmanager
from pathlib import Path
from typing import TYPE_CHECKING, Protocol, Self

from gate_runner import gate_lease, machine_history
from gate_runner.notice import scrub
from gate_runner.runner import RunResult, run_runner
from gate_runner.slot_queue import estimate

if TYPE_CHECKING:
    from collections.abc import Callable, Generator, Mapping


class SlotSession:
    def __init__(
        self, notice: Callable[[str], None], show: Callable[[str], None], env: Mapping[str, str], *, stop: threading.Event | None = None
    ) -> None:
        self.stack = ExitStack()
        self.waited: float | None = None
        self.notice = notice
        self.show = show
        self.wait_total = 0.0
        self.ran = self.total = 0
        self.env = env
        self.stop = stop

    def acquire(self, root: Path, *, slots: int | None, env: Mapping[str, str], label: str, say: Callable[[str], None]) -> float:
        if self.waited is None:
            self.waited = self.stack.enter_context(gate_lease.suite_slot(root, slots=slots, env=env, label=label, say=say))
            return self.waited
        return 0.0

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc: object) -> None:
        self.stack.close()

    def record(self, *, wait: float, ran: int, total: int) -> None:
        self.wait_total += wait
        self.ran += ran
        self.total += total
        machine_history.record_metrics(self.env, wait=self.wait_total, ran=self.ran, total=self.total)

    def run(
        self, args: RunArguments, left: Callable[[], list[tuple[str, str]]], passed: Path, total: int
    ) -> tuple[list[tuple[str, str]], RunResult | None]:
        cwd = Path(args.cwd).resolve()
        root = (Path(args.lease_root) if args.lease_root else gate_lease.default_root(self.env)).resolve()
        slots = gate_lease.default_test_slots(self.env) if args.slots is None else args.slots
        waited = self.acquire(
            root,
            slots=slots,
            env={**self.env, "GATE_TEST_ESTIMATE": str(estimate(machine_history.path(self.env), len(left())))},
            label=f"gate in {cwd}",
            say=self.notice,
        )
        todo = left()
        self.record(wait=waited, ran=len(todo), total=total)
        if not todo:
            return todo, None
        env = {
            **scrub(self.env),
            "GATE_RUNNER_PASSED": str(passed),
            "GATE_RUNNER_FAILURES": str(passed.with_suffix(".failures.json")),
            "GATE_LEASE_ROOT": str(root),
            "GATE_TEST_SLOTS": str(slots),
            "GATE_RUNNER_TEST_PID": str(os.getpid()),
        }
        return todo, run_runner(
            args.runner,
            [path for path, _ in todo],
            cwd=cwd,
            wall=args.wall,
            idle=args.idle,
            stall=args.stall,
            on_output=self.show,
            env=env,
            stop=self.stop,
        )


@contextmanager
def test_signals(stop: threading.Event) -> Generator[None]:
    if threading.current_thread() is not threading.main_thread():
        yield
        return
    previous = {number: signal.getsignal(number) for number in (signal.SIGTERM, signal.SIGHUP)}

    def cancel(_number: int, _frame: object) -> None:
        stop.set()

    try:
        for number in previous:
            signal.signal(number, cancel)
        yield
    finally:
        for number, handler in previous.items():
            signal.signal(number, handler)


class RunArguments(Protocol):
    cwd: str
    lease_root: str | None
    slots: int | None
    receipts: str | None
    runner: list[str]
    wall: float
    idle: float
    stall: float
