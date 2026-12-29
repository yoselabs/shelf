"""`python -m gate_runner`: `test`, `changed`, `steps`, `capped`, and the state verbs `start`, `passed`, `pre-push`.

`capped --max-rss-mb N -- CMD...` runs CMD and stops its process tree when its resident set passes N (`gate_runner.capped`).

`steps [--runner just] [--fail-fast] [--step-limit S] STEP...` runs the gate's steps at once, each into its own log; exit 1 when one failed.
`--static-step NAME` marks lint/type steps whose failure cancels every `--test-step NAME`, without ordering green runs.
Exit codes of `steps`: 0 every step passed; 1 a check failed (or was not judged); 2 usage; 70 the gate itself failed (an internal
error in a step's run, not a check); 75 another gate holds the slot and `--wait` allowed no queuing.
Output is small by default (`gate_runner.compact`): green is one line `gate ok: 13 steps (2 skipped), 142s`; red is per failed step
`FAIL NAME (exit N) Ns | log PATH | rerun: just NAME`
(plus its pytest `FAILED ...` ids) and `gate FAIL: a b (2 of 13 steps), 142s`. A queued gate says so
once, then every 5 minutes, naming the holder, and `got the gate slot after Ns` once. `$GATE_VERBOSE` set restores the long form on
stderr: line 1 `gate: run <id> logs <folder>`, then per step `gate NAME: running`, `skipped (why)`, `pass Ns` or `FAIL (exit N) Ns`,
and `gate NAME: still running Ns, last output Ns ago` for a step silent `--heartbeat` seconds (default 30), a failed step's log head and
tail, one line per step.
Step logs are written as the step runs in the run's folder; `summary.json` there (and in its parent, the worktree's latest)
says per step why it ran or was skipped, its state while the run goes, the load average and the rerun command (see `gate_runner.runlog`).
`--plan` prints what would run for the current changes and why, and runs nothing.
`--opens` prints, after the timing line, the file opens and process starts each step's Python processes made (`gate_runner.opens`).
`--reads` judges each step's declared inputs against the files its Python processes read, and says what it cannot see (`gate_runner.reads`);
exit 1 when a step reads a file its inputs omit. Use it with `--all`, so no step is skipped unjudged.
`$GATE_STEP_BUDGET` (default 60) and `$GATE_BUDGET` are seconds; without `$GATE_BUDGET` the gate budget is measured from the history.

A step that declares its input files in `.config/gate-inputs.toml` and whose inputs did not change is not started (`gate_runner.inputs`);
`--all` runs every step. So does a clean tree no gate has passed (a fresh clone, a merge, a reset: nothing "changed", so nothing was
judged). `$GATE_FAIL_FAST` set is `--fail-fast`. SIGTERM and SIGHUP stop every step's tree, as Ctrl-C does.

`changed [--scope all] [--config FILE]... [--not GLOB]... GLOB...` prints the files a per-file linter must check, NUL-separated
(`xargs -0`): those changed against the merge-base with the upstream and origin's default branch
matching a glob, or every matching file when `--scope all`, a `--config` file
changed, or there is no base (see `gate_runner.changed`).

`steps` starts nothing on HEAD's clean tree once it passed `check` (a receipt), bar the steps that read more than it; `--all` always runs.
`start`, `passed --gate NAME` and `pre-push --gate NAME -- CMD...` keep a record of the trees a gate passed (see `gate_runner.state`), so a
push does not run the gate again on the exact content that just passed it. `pre-push` runs no CMD for a push of only tags
(`gate_runner.tag_push`: the tag check alone). Else it skips CMD only when the tree is clean, HEAD is what
is pushed (`PRE_COMMIT_TO_REF`, when the hook runner gives it) and its key is recorded; anything else runs CMD in place of this process.
A skip still runs the steps whose `[wide]` reason is `change-set` or `outside-files` (`inputs.always_steps`):
a green tree says nothing about them.
Outside a git repo `start` and `passed` do nothing and `pre-push` runs CMD.

`python -m gate_runner test [OPTIONS] -- RUNNER...`: run the units a plan lists that have not already passed, under a box test slot.

The plan arrives on stdin, one unit per line: `unit<TAB>key`. The unit is what the runner is given; the key says what its result
depends on (empty: never skip it). A unit whose key is in the receipts file already passed on exactly that input and is skipped. The rest
are passed to `RUNNER` (any command taking the units as its last arguments and exiting 0 when they are green) under a lease, so gates
started at once queue instead of thrashing the box; when it exits 0, each is recorded. When it fails but
ran to its end, only the units it wrote, one per line, to the file named by `$GATE_RUNNER_PASSED` are recorded.
The runner can write `$GATE_RUNNER_FAILURES` as JSON mapping suite names to failing test IDs. A later pass on the same key names
the suite and its prior IDs as a flake. Stopped runners record only explicitly completed suites.
Exit 0: green or nothing to run; 1: the runner failed or was stopped by the wall or idle limit; 2: usage.
Notices go to the descriptor in `$GATE_NOTICE_FD`
while it is still the one the gate announced (`gate_runner.notice`), else to stderr.
The core knows no language: the plan, the receipts and the runner contract are all it uses.
"""

from __future__ import annotations

import argparse
import getpass
import os
import socket
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import TYPE_CHECKING, TextIO

from gate_runner import budget, history, inputs, reads, suite_results
from gate_runner import changed as changed_files
from gate_runner import opens as step_opens
from gate_runner.capped import capped_parser, run_capped
from gate_runner.cli_history import history_parser, run_history
from gate_runner.cli_steps import steps_parser
from gate_runner.compact import outline
from gate_runner.errors import GateError
from gate_runner.gate_lease import (
    BUSY,
    REPEAT_WAIT_NOTICE,
    LeaseBusyError,
    default_root,
    gate_holder,
    heavy_slot,
    hold,
    lease_label,
    wait_message,
)
from gate_runner.notice import descriptor
from gate_runner.pre_push import PrePush, run_pre_push
from gate_runner.receipts import Receipts
from gate_runner.recorder import recorder
from gate_runner.release_env import forget_retry, notice_reused
from gate_runner.runlog import RunLog, open_run
from gate_runner.runner import RUNNER_IDLE_S, RUNNER_STALL_S
from gate_runner.scope import member_invocation, scope_steps
from gate_runner.slot_session import RunArguments, SlotSession, run_series, test_signals
from gate_runner.state import GateState, common_dir
from gate_runner.steps import Step, run_and_report
from gate_runner.stop import stop_on_terminate

if TYPE_CHECKING:
    from collections.abc import Sequence

__all__ = ["REPEAT_WAIT_NOTICE", "main", "notice", "parse_plan", "wait_message"]

GATE = "check"


class PlanError(GateError, ValueError):
    pass


def parse_plan(text: str) -> list[tuple[str, str]]:
    plan: list[tuple[str, str]] = []
    for number, line in enumerate(text.splitlines(), start=1):
        if not line.strip():
            continue
        fields = line.split("\t")
        if len(fields) > 2:
            message = f"plan line {number} has {len(fields)} fields, want path or path<TAB>key"
            raise PlanError(message)
        plan.append((fields[0], fields[1] if len(fields) == 2 else ""))
    return plan


def notice(text: str) -> None:
    line = f"gate-runner: {text}\n".encode()
    fd = descriptor(os.environ)
    if fd is not None:
        try:
            os.write(fd, line)
        except OSError:
            pass
        else:
            return
    sys.stderr.buffer.write(line)
    sys.stderr.flush()


def _receipts(given: str | None, repo: Path) -> Receipts | None:
    run = os.environ.get("GATE_DETAIL_DIR") or f"{time.strftime('%Y%m%d-%H%M%S')}-{os.getpid()}"
    shared = Path(given) if given else common_dir(repo, os.environ)
    path = shared if given else shared / "gate-receipts.json" if shared else None
    return Receipts(path, run=run) if path is not None else None


def _show(line: str) -> None:
    sys.stdout.write(line)
    sys.stdout.flush()


def _lease_root(given: str | None) -> Path:
    if given:
        return Path(given)
    return default_root(os.environ)


def _test(args: RunArguments, stdin: TextIO, session: SlotSession) -> int:
    if not args.runner:
        notice("test: give the runner command after --")
        return 2
    try:
        plan = parse_plan(stdin.read())
    except PlanError as err:
        notice(str(err))
        return 2
    receipts = _receipts(args.receipts, Path(args.cwd).resolve())
    if receipts is None:
        notice("not in a git repository: give --receipts")
        return 2
    if not plan and not session.planned:
        notice("test: the plan holds 0 suites: nothing judged, so this run records no pass")
        GateState(Path(args.cwd).resolve(), receipts, os.environ).unjudged("test planned 0 suites")
    return _run_planned(args, plan, receipts, session)


def _run_planned(args: RunArguments, plan: list[tuple[str, str]], receipts: Receipts, session: SlotSession) -> int:
    if not suite_results.pytest_unfiltered(session.env):
        plan = [(path, "") for path, _ in plan]
    reported = 0

    def left() -> list[tuple[str, str]]:
        nonlocal reported
        todo = [(path, key) for path, key in plan if not (key and receipts.has(path, key))]
        if len(plan) - len(todo) > reported:
            reported = len(plan) - len(todo)
            notice(f"{reported} suite(s) skipped, unchanged since they passed")
            receipts.report_reused(plan, todo, notice)
            notice_reused(plan, todo, os.environ, notice)
        return todo

    if not left():
        session.record(wait=0.0, ran=0, total=len(plan))
        notice("nothing to run")
        return 0
    began = time.monotonic()
    with tempfile.TemporaryDirectory() as scratch:
        passed = Path(scratch) / "passed"
        todo, outcome = session.run(args, left, passed, len(plan))
        results = suite_results.SuiteResults.read(passed, outcome)
    if outcome is None:
        notice("nothing to run")
        return 0
    skipped, secs = len(plan) - len(todo), time.monotonic() - began
    notice(f"test: ran {len(todo)} of {len(plan)} suite(s), {skipped} unchanged since they passed -- {secs:.0f}s")
    if outcome.stopped:
        forget_retry(os.environ)
        if outcome.stopped == "stall":
            notice(f"no output and no CPU for {args.stall:g} s; process tree stopped")
        else:
            notice(f"the runner was stopped by the {outcome.stopped} limit")
    results.record(receipts, todo, outcome, notice)
    return 0 if outcome.ok else 1


def _changed(args: argparse.Namespace) -> int:
    files = changed_files.select(Path(args.repo).resolve(), args.patterns, args.config, skip=args.skip, scope=args.scope)
    sys.stdout.write("".join(f"{path}\0" for path in files))
    return 0


def _say(line: str) -> None:
    sys.stderr.write(f"{line}\n")
    sys.stderr.flush()


def _decide(
    args: argparse.Namespace, repo: Path, receipts: Receipts | None, files: dict[str, str] | None
) -> tuple[dict[str, str], dict[str, str]]:
    if args.all:
        return {}, {name: f"run {name}: --all" for name in args.names}
    return inputs.explain(repo, args.names, receipts, files, os.environ)


def _plan(args: argparse.Namespace, repo: Path) -> int:
    receipts = _receipts(None, repo)
    skip, why = _decide(args, repo, receipts, inputs.files_of(repo, os.environ) if receipts is not None else None)
    for name in args.names:
        _show((skip[name] if name in skip else why.get(name, f"run {name}")) + "\n")
    return 0


def _green_tree(args: argparse.Namespace, repo: Path) -> bool:
    receipts = args.receipts
    if args.all or receipts is None or not receipts.remembers(f"gate-{GATE}") or not GateState(repo, receipts, os.environ).green(GATE):
        return False
    always = [name for name in args.names if name in inputs.always_steps(repo)]
    more = f"; still running {', '.join(always)} (they read more than the tree)" if always else ""
    _say(f"gate ok: tree already passed `{GATE}`{more}")
    args.names, args.all = always, True
    return not always


def _refused(args: argparse.Namespace, *, fail_fast: bool) -> str:
    if set(args.test_step) & set(args.static_step):
        return "steps: a test step cannot also be a static step"
    if len(set(args.names)) != len(args.names):
        return "steps: a step is named twice"
    if fail_fast and args.all:
        return "steps: --fail-fast and --all do not mix: the release gate shows every failure"
    return ""


def _steps(args: argparse.Namespace) -> int:
    fail_fast = args.fail_fast or os.environ.get("GATE_FAIL_FAST", "").lower() not in ("", "0", "false", "no")
    if refusal := _refused(args, fail_fast=fail_fast):
        notice(refusal)
        return 2
    stop_on_terminate()
    repo = Path(args.repo).resolve()
    labels = dict(args.label)
    partial = not args.all and member_invocation(repo, Path(args.invoked_from) if args.invoked_from else None)
    names, project = (
        scope_steps(args.names, labels, repo, Path(args.invoked_from)) if args.invoked_from and not args.all else (list(args.names), None)
    )
    if project is not None or partial:
        args.names = names
        project = project or "workspace member"
        if args.plan:
            _say(f"gate: run from {project}/: only the {project} project's steps")
        else:
            _say(f"gate: run from {project}/: only the {project} project's steps; no pass is recorded for the whole tree")
            GateState(repo, _receipts(None, repo) or Receipts(Path(os.devnull)), os.environ).unjudged(
                f"only the {project} project was judged"
            )
    if args.plan:
        return _plan(args, repo)
    args.receipts = None if partial else _receipts(None, repo)
    if _green_tree(args, repo):
        return 0
    run = open_run(repo, os.environ, argv=["python", "-m", "gate_runner", *args.argv], runner=args.runner)
    if run is None:
        _say("gate: logs are not kept: no folder could be written (a failed step's log is shown only with $GATE_VERBOSE)")
    elif os.environ.get("GATE_VERBOSE"):
        _say(f"gate: run {run.run} logs {run.folder}" + (" (the git directory is not writable: temp folder)" if run.degraded else ""))
    args.entered = GateState(repo, args.receipts, os.environ).noted() if args.receipts is not None else None
    label, same = lease_label(repo, args.names, args.bead or os.environ.get("GATE_BEAD", ""), os.environ)
    holder = gate_holder(os.environ, home=Path.home(), user=getpass.getuser(), host=socket.gethostname(), cwd=repo)
    queued_at = time.monotonic()
    try:
        with (
            hold(
                _lease_root(args.lease_root),
                slots=args.gate_slots,
                wait_limit=args.gate_wait,
                label=label,
                same=same,
                holder=holder,
                wait_total=args.wait,
                env=os.environ,
                say=_say,
            ) as env,
            tempfile.TemporaryDirectory() as folder,
        ):
            queued = time.monotonic() - queued_at
            return _gate_held(args, repo, labels=labels, run=run, env=env, folder=folder, fail_fast=fail_fast, holder=holder, queued=queued)
    except LeaseBusyError as busy:
        _say(f"gate: busy: {busy}")
        if run is not None:
            run.gate_wait_seconds = time.monotonic() - queued_at
            run.finish("busy")
        return BUSY


def _judged_files(repo: Path, receipts: Receipts | None, entered: str | None) -> tuple[dict[str, str] | None, str | None]:
    if receipts is None:
        return None, None
    held = GateState(repo, receipts, os.environ).holding(entered)
    return inputs.files_of(repo, os.environ), held


def _gate_held(
    args: argparse.Namespace,
    repo: Path,
    *,
    labels: dict[str, str],
    run: RunLog | None,
    env: dict[str, str],
    folder: str,
    fail_fast: bool,
    holder: str,
    queued: float,
) -> int:
    receipts = args.receipts
    if run is not None:
        run.gate_wait_seconds = queued
    files, held = _judged_files(repo, receipts, args.entered)
    skip, why = _decide(args, repo, receipts, files)
    if run is not None:
        run.judged(held)
    hooked = step_opens.prepare(Path(folder)) if args.opens or args.reads else None
    counted = hooked if args.opens else None
    step_env = {**env, "GATE_READS_ROOT": reads.root_env(repo)} if args.reads else env
    if args.invoked_from and not args.all:
        step_env = {**step_env, "GATE_INVOKED_FROM": str(Path(args.invoked_from).resolve())}
    if run is not None:
        step_env = {**step_env, "GATE_DETAIL_DIR": str(run.folder)}
        run.plan(args.names, skip, why)

    def began(name: str) -> None:
        if run is not None and name not in skip:
            run.mark(name, "running")

    def ended(step: Step) -> None:
        if run is not None and step.name not in skip:
            run.step_finished(step)

    gate_budget, source = _budget(args, run, [n for n in args.names if n not in skip])
    code = 1
    try:
        code = run_and_report(
            args.names,
            env=step_env,
            runner=args.runner,
            step_budget=args.step_budget,
            gate_budget=gate_budget,
            say=_say,
            skip=skip,
            why=why,
            labels=labels,
            step_limit=args.step_limit,
            halt=threading.Event() if fail_fast else None,
            opens=counted,
            hook=hooked,
            finished=recorder(repo, receipts, files, os.environ, notice),
            logs=run.folder if run is not None else None,
            heartbeat=args.heartbeat,
            started=began,
            ended=ended,
            outline=None if os.environ.get("GATE_VERBOSE") else outline,
            queued=queued,
            load=lambda: "; ".join(filter(None, [source, run.watch.text() if run is not None else ""])),
            heavy=inputs.heavy(repo),
            test_steps=args.test_step,
            static_steps=args.static_step,
            slot=heavy_slot(
                _lease_root(args.lease_root), slots=args.heavy_slots, label=f"gate in {repo}", env=os.environ, say=_say, holder=holder
            ),
        )
        if args.reads and hooked is not None:
            report, under = reads.audit(repo, [n for n in args.names if n not in skip], hooked, args.runner)
            for line in report:
                _say(line)
            code = 1 if under else code
    except BaseException:
        if run is not None:
            run.finish("interrupted")
        raise
    if run is not None:
        run.finish("ok" if code == 0 else f"FAIL (exit {code})")
        if code == 0 and (unproven := run.skipped_unproven()):
            _say(f"gate: exit 0 but {', '.join(unproven)} were skipped without a receipt: the run is {run.verdict}, not a pass")
            return 1
    return code


def _budget(args: argparse.Namespace, run: RunLog | None, ran: Sequence[str]) -> tuple[float, str]:
    rows = history.read(run.root) if run is not None and args.gate_budget is None else []
    return budget.gate_budget(args.gate_budget, rows, ran)


def _state(args: argparse.Namespace, stdin: TextIO) -> int:
    repo = Path(args.repo).resolve()
    receipts = _receipts(args.receipts, repo)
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


def main(argv: Sequence[str] | None = None, *, stdin: TextIO | None = None) -> int:
    parser = argparse.ArgumentParser(prog="gate-runner", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("test-series", help="run JSON {argv, plan} test passes from stdin, sharing one lazily acquired test slot")
    test = sub.add_parser("test", help="run the planned suites that have not passed on this input")
    test.add_argument(
        "--receipts", help="the receipts file (JSON; default: gate-receipts.json in the git directory); recorded suites are skipped"
    )
    test.add_argument("--lease-root", help="the lease folder (default $GATE_LEASE_ROOT, else ~/.cache/gate-leases)")
    test.add_argument(
        "--slots",
        type=int,
        help="runs allowed at once on this box (default $GATE_TEST_SLOTS, else 1 with mdatp on PATH, else min(2, max(1, CPUs // 6)))",
    )
    test.add_argument("--wall", type=float, default=3600.0, help="seconds the runner may take before its tree is stopped")
    test.add_argument("--idle", type=float, default=RUNNER_IDLE_S, help="seconds the runner may stay silent before its tree is stopped")
    test.add_argument("--stall", type=float, default=RUNNER_STALL_S, help="seconds without output or CPU progress (0 disables)")
    test.add_argument("--cwd", default=".", help="where the runner runs (default: here)")
    test.add_argument("runner", nargs=argparse.REMAINDER, metavar="-- RUNNER", help="the command; the units are appended to it")
    for verb, help_text in (
        ("start", "note the working tree as a gate begins"),
        ("passed", "record the noted tree as green for a gate, if it is unchanged"),
        ("pre-push", "run CMD unless HEAD's tree is recorded green for the gate"),
        ("unjudged", "note that a step judged nothing: `passed` then records nothing"),
    ):
        sp = sub.add_parser(verb, help=help_text)
        sp.add_argument("--repo", default=".", help="the repo (default: here)")
        sp.add_argument("--receipts", help="the receipts file (default: gate-receipts.json in the git directory)")
        if verb in {"passed", "pre-push"}:
            sp.add_argument("--gate", default="check", help="the gate (default: check)")
        if verb == "unjudged":
            sp.add_argument("--reason", required=True, help="why nothing was judged")
        if verb == "pre-push":
            sp.add_argument("--runner", default="just", help="runs the steps that read more than the tree (default: just)")
            sp.add_argument("cmd", nargs=argparse.REMAINDER, metavar="-- CMD")
    ch = sub.add_parser("changed", help="print the files a per-file linter must check, NUL-separated")
    ch.add_argument("--repo", default=".", help="the repo (default: here)")
    ch.add_argument("--scope", choices=("changed", "all"), default="changed", help="`all` prints every matching file")
    ch.add_argument("--config", action="append", default=[], help="a file (or glob) whose change selects everything")
    ch.add_argument("--not", dest="skip", action="append", default=[], metavar="GLOB", help="never select a path matching this")
    ch.add_argument("patterns", nargs="+", metavar="GLOB")
    steps_parser(sub)
    history_parser(sub)
    capped_parser(sub)
    args = parser.parse_args(argv)
    args.argv = list(sys.argv[1:] if argv is None else argv)
    if args.command == "steps":
        return _steps(args)
    if args.command == "changed":
        return _changed(args)
    if args.command == "history":
        return run_history(args)
    if args.command == "capped":
        return run_capped(args)
    if args.command not in {"test", "test-series"}:
        return _state(args, stdin if stdin is not None else sys.stdin)
    return _testing(args, parser, stdin if stdin is not None else sys.stdin)


def _testing(args: argparse.Namespace, parser: argparse.ArgumentParser, stdin: TextIO) -> int:
    stop = threading.Event()
    with test_signals(stop), SlotSession(notice, _show, dict(os.environ), stop=stop) as session:
        if args.command == "test-series":
            return run_series(parser.parse_args, stdin, _test, session)
        args.runner = args.runner[1:] if args.runner[:1] == ["--"] else args.runner
        return _test(args, stdin, session)
