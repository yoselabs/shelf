from __future__ import annotations

import tempfile
import time
from dataclasses import replace
from pathlib import Path
from typing import TYPE_CHECKING

from gate_runner import inputs, suite_results
from gate_runner.cli_state import receipts_for
from gate_runner.errors import GateError
from gate_runner.release_env import forget_retry, notice_reused
from gate_runner.state import GateState

if TYPE_CHECKING:
    from collections.abc import Callable
    from typing import TextIO

    from gate_runner.receipts import Receipts
    from gate_runner.runner import RunResult
    from gate_runner.slot_session import RunArguments, SlotSession


class PlanError(GateError, ValueError):
    pass


_PLAN_FIELDS = 2


def parse_plan(text: str) -> list[tuple[str, str]]:
    plan: list[tuple[str, str]] = []
    for number, line in enumerate(text.splitlines(), start=1):
        if not line.strip():
            continue
        fields = line.split("\t")
        if len(fields) > _PLAN_FIELDS:
            message = f"plan line {number} has {len(fields)} fields, want path or path<TAB>key"
            raise PlanError(message)
        plan.append((fields[0], fields[1] if len(fields) == _PLAN_FIELDS else ""))
    return plan


def run_test(args: RunArguments, stdin: TextIO, session: SlotSession, receipts_for: Callable[[str | None, Path], Receipts | None]) -> int:
    if not args.runner:
        session.notice("test: give the runner command after --")
        return 2
    try:
        plan = parse_plan(stdin.read())
    except PlanError as err:
        session.notice(str(err))
        return 2
    receipts = receipts_for(args.receipts, Path(args.cwd).resolve())
    if receipts is None:
        session.notice("not in a git repository: give --receipts")
        return 2
    if not plan:
        session.notice("test: the plan holds 0 suites: nothing judged, so this run records no pass")
        GateState(Path(args.cwd).resolve(), receipts, session.env).unjudged("test planned 0 suites")
    return run_planned(args, plan, receipts, session)


def run_planned(args: RunArguments, plan: list[tuple[str, str]], receipts: Receipts, session: SlotSession) -> int:
    if not suite_results.pytest_unfiltered(session.env):
        plan = [(path, "") for path, _ in plan]
    reported = 0

    def left() -> list[tuple[str, str]]:
        nonlocal reported
        todo = [(path, key) for path, key in plan if not (key and receipts.has(path, key))]
        if len(plan) - len(todo) > reported:
            reported = len(plan) - len(todo)
            session.notice(f"{reported} suite(s) skipped, unchanged since they passed")
            receipts.report_reused(plan, todo, session.notice)
            notice_reused(plan, todo, session.env, session.notice)
        return todo

    if not left():
        session.record(wait=0.0, ran=0, total=len(plan))
        session.notice("nothing to run")
        return 0
    began = time.monotonic()
    with tempfile.TemporaryDirectory() as scratch:
        passed = Path(scratch) / "passed"
        todo, outcome = session.run(args, left, passed, len(plan))
        results = suite_results.SuiteResults.read(passed, outcome)
        if session.memory is not None and (reason := session.memory.reason):
            results = replace(results, passed=set(), failed={}, not_judged=reason)
    if outcome is None:
        session.notice("nothing to run")
        return 0
    skipped, secs = len(plan) - len(todo), time.monotonic() - began
    session.notice(f"test: ran {len(todo)} of {len(plan)} suite(s), {skipped} unchanged since they passed -- {secs:.0f}s")
    _notice_stopped(outcome, args, session)
    results.record(receipts, todo, outcome, session.notice)
    if results.not_judged:
        _invalidate_run(Path(args.cwd).resolve(), receipts, session, results.not_judged)
        suite_results.not_judged(session.env, results.not_judged)
    return 0 if outcome.ok else 1


def _notice_stopped(outcome: RunResult, args: RunArguments, session: SlotSession) -> None:
    if not outcome.stopped:
        return
    forget_retry(session.env)
    if outcome.stopped == "stall":
        session.notice(f"no output and no CPU for {args.stall:g} s; process tree stopped")
    elif outcome.stopped != "rss":
        session.notice(f"the runner was stopped by the {outcome.stopped} limit")


def _invalidate_run(repo: Path, receipts: Receipts, session: SlotSession, reason: str) -> None:
    files = inputs.files_of(repo, session.env)
    keys = inputs.step_keys(repo, tuple(inputs.declared(repo)), files, session.env) if files is not None else {}
    for ledger in (receipts, receipts_for(None, repo)):
        if ledger is None:
            continue
        GateState(repo, ledger, session.env).unjudged(reason)
        for key in keys.values():
            ledger.discard(key)
