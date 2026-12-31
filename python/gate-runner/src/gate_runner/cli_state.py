from __future__ import annotations

import os
import time
from pathlib import Path
from typing import TYPE_CHECKING, NamedTuple, Protocol

from gate_runner.pre_push import PrePush, run_pre_push
from gate_runner.receipts import Receipts
from gate_runner.state import GateState, common_dir

if TYPE_CHECKING:
    from collections.abc import Callable
    from typing import TextIO

    from gate_runner.runlog import RunLog
    from gate_runner.steps import Step


class StateArguments(Protocol):
    repo: str
    receipts: str | None
    command: str
    gate: str
    reason: str
    cmd: list[str]
    runner: str


class GateFinish(Protocol):
    @property
    def verdict(self) -> str: ...

    def finish(self, state: str) -> None: ...

    def skipped_unproven(self) -> list[str]: ...


def receipts_for(given: str | None, repo: Path) -> Receipts | None:
    run = os.environ.get("GATE_DETAIL_DIR") or f"{time.strftime('%Y%m%d-%H%M%S')}-{os.getpid()}"
    shared = Path(given) if given else common_dir(repo, os.environ)
    path = shared if given else shared / "gate-receipts.json" if shared else None
    return Receipts(path, run=run) if path is not None else None


def run_state(args: StateArguments, stdin: TextIO, notice: Callable[[str], None]) -> int:
    repo = Path(args.repo).resolve()
    receipts = receipts_for(args.receipts, repo)
    if args.command == "pre-push":
        return run_pre_push(PrePush(repo, receipts, args.gate, args.cmd, args.runner, os.environ, notice), stdin)
    if receipts is None:
        return 0
    gate = GateState(repo, receipts, os.environ)
    if args.command == "start":
        gate.start()
    elif args.command == "unjudged":
        gate.unjudged(args.reason)
    elif (reason := gate.unjudged_reason()) is not None:
        gate.passed(args.gate)
        notice(f"judged nothing ({reason}): nothing recorded for `{args.gate}`")
    elif not gate.passed(args.gate):
        notice(f"the tree did not stay as `start` noted it, or no start was noted: nothing recorded for `{args.gate}`")
    return 0


def finish_gate(run: GateFinish | None, code: int, pending: Path, say: Callable[[str], None]) -> int:
    reason = pending.read_text(encoding="utf-8").strip() if pending.is_file() else ""
    if code == 0 and reason:
        say(reason)
    if run is not None:
        run.finish(("not judged" if reason else "ok") if code == 0 else f"FAIL (exit {code})")
        if code == 0 and (unproven := run.skipped_unproven()):
            say(f"gate: exit 0 but {', '.join(unproven)} were skipped without a receipt: the run is {run.verdict}, not a pass")
            return 1
    return code


class Events(NamedTuple):
    started: Callable[[str], None]
    launched: Callable[[str], None]
    ended: Callable[[Step], None]


def run_events(run: RunLog | None, skip: dict[str, str]) -> Events:
    def began(name: str) -> None:
        if run is not None and name not in skip:
            run.mark(name, "running")

    def launched(name: str) -> None:
        if run is not None and name not in skip:
            run.launched(name)

    def ended(step: Step) -> None:
        if run is not None and step.name not in skip:
            run.step_finished(step)

    return Events(began, launched, ended)
