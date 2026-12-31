"""`python -m gate_runner_python`: `plan` names the package suites a change reaches; `run` is the pytest runner `gate-runner test` calls.

`packages [--all]` prints the package directories the change reaches (the changed ones, their dependents, the lock read per package).

`plan [--plan] [--explain] [--reach N]` prints the pytest paths the change reaches, or with `--plan` one `path<TAB>key` per suite.

`run [--workers auto|N] [--wall S] [--idle S] [--nice N] [--pytest-args "ARGS"] PATH...` runs the paths in pytest stages (parallel, serial,
quarantine); exit 0 when none failed (a failing quarantined test is reported, not blocking), 1 otherwise.
"""

from __future__ import annotations

import argparse
import json
import os
import shlex
import sys
import tempfile
from pathlib import Path
from typing import TYPE_CHECKING

from gate_runner.git_env import clear_git_location
from gate_runner.suite_results import not_judged

from gate_runner_python.compact import Compact
from gate_runner_python.durations import summarize
from gate_runner_python.graph import lock_touched, workspace
from gate_runner_python.run_plan import build, discover, package_names, shared
from gate_runner_python.select import affected, affected_packages, changed_files, everything, merge_base, plan, reach, wide_alarm, wideners
from gate_runner_python.stages import RELEASE_CAP, STAGE_IDLE_S, STAGE_STALL_S, failed_suites, run_tests

if TYPE_CHECKING:
    from gate_runner.machine_load import QuietMachine

    from gate_runner_python.stages import Outcome

PASSED_ENV = "GATE_RUNNER_PASSED"


def _run(args: argparse.Namespace, machine: QuietMachine | None) -> int:
    def show(line: str) -> None:
        sys.stdout.write(line)
        sys.stdout.flush()

    compact: Compact | None = None
    if not os.environ.get("GATE_RUNNER_FULL"):
        folder = Path(tempfile.gettempdir()) / "gate-runner-python"
        folder.mkdir(exist_ok=True)
        compact = Compact(show, folder / f"{Path.cwd().name}-last-test.log")

    workers = None if args.workers == "auto" else int(args.workers)
    env = dict(os.environ)
    report = env.pop(PASSED_ENV, None)
    if report:
        Path(report).write_text("", encoding="utf-8")
    failures = env.pop("GATE_RUNNER_FAILURES", None)
    outcome = run_tests(
        args.paths,
        cwd=Path.cwd(),
        workers=workers,
        env=env,
        wall=args.wall,
        idle=args.idle,
        stall=args.stall,
        on_output=compact.feed if compact else show,
        extra=shlex.split(args.pytest_args),
        nice=args.nice,
        progress=Path(report) if report else None,
        grow_to=RELEASE_CAP if args.release_pool else None,
        machine=machine,
    )
    if compact:
        compact.finish()
    _suite_results(args.paths, outcome, report=report, failures=failures)
    if (detail := os.environ.get("GATE_DETAIL_DIR")) and outcome.durations:
        (Path(detail) / "test.detail.json").write_text(json.dumps(summarize(outcome.durations)), encoding="utf-8")
    for stage in outcome.stages:
        if stage.stopped:
            if stage.stopped == "stall":
                sys.stderr.write(f"gate-runner-python: {stage.name}: no output and no CPU for {args.stall:g} s; process tree stopped\n")
            else:
                sys.stderr.write(f"gate-runner-python: {stage.name} stage stopped by the {stage.stopped} limit\n")
    if outcome.quarantined_failed:
        sys.stderr.write("gate-runner-python: a quarantined test failed: reported, not blocking\n")
    return 0 if outcome.ok else 1


def _suite_results(paths: list[str], outcome: Outcome, *, report: str | None, failures: str | None) -> None:
    for nodeid in outcome.not_judged:
        reason = "not judged, machine overloaded, run again" if nodeid in outcome.unfinished else "not judged: machine overloaded"
        not_judged(os.environ, f"{nodeid}: {reason}")
    if report and outcome.collect_only:
        Path(report).with_suffix(".collect_only").write_text("1", encoding="utf-8")
    elif report:
        completed = set(Path(report).read_text(encoding="utf-8").split("\n")[:-1]) | set(outcome.passed)
        completed.difference_update(outcome.empty)
        if outcome.not_judged or outcome.unfinished or (outcome.untrusted and os.environ.get("BLUEPRINT_RELEASE_RETRY")):
            completed.clear()
        Path(report).write_text("".join(f"{path}\n" for path in paths if path in completed), encoding="utf-8")
    if failures:
        Path(failures).write_text(json.dumps(failed_suites(paths, Path.cwd(), outcome.failed)), encoding="utf-8")


def _lock(repo: Path) -> set[str] | None:
    start = merge_base(repo)
    return None if start is None else lock_touched(repo, start)


EXPLAIN_FILES = 5


def explain_line(changed: list[str] | None) -> str:
    if changed is None:
        return "affected: base unknown: every suite"
    shown = " ".join(changed[:EXPLAIN_FILES]) or "-"
    more = f" (+{len(changed) - EXPLAIN_FILES} more)" if len(changed) > EXPLAIN_FILES else ""
    return f"affected: {len(changed)} changed file(s): {shown}{more}"


def main(argv: list[str] | None = None, *, machine: QuietMachine | None = None) -> int:
    clear_git_location(os.environ)
    parser = argparse.ArgumentParser(prog="gate_runner_python", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    sel = sub.add_parser("plan", help="the package suites a change reaches")
    sel.add_argument("--repo", default=".", help="the repo (default: cwd)")
    sel.add_argument("--explain", action="store_true", help="also print the changed files to stderr")
    sel.add_argument("--plan", action="store_true", help="print `path<TAB>key` per suite (the input of `gate-runner test`)")
    sel.add_argument("--all", action="store_true", help="every suite, whatever changed (the release run)")
    sel.add_argument("--reach", type=int, metavar="N", help="print how many suites each of the last N commits reaches, then exit")
    pk = sub.add_parser("packages", help="the package directories a change reaches (for a step that runs once per package)")
    pk.add_argument("--repo", default=".", help="the repo (default: cwd)")
    pk.add_argument("--all", action="store_true", help="every package, whatever changed")
    run = sub.add_parser("run", help="run pytest paths in stages (the runner `gate-runner test` calls)")
    run.add_argument(
        "--workers", default="auto", help="xdist workers for the parallel stage: a number, or auto (sized to the tests and box)"
    )
    run.add_argument("--release-pool", action="store_true", help="allow up to eight workers when CPU and memory are free")
    run.add_argument("--wall", type=float, default=3600.0, help="seconds a stage may take before its tree is stopped")
    run.add_argument("--idle", type=float, default=STAGE_IDLE_S, help="seconds a stage may stay silent before its tree is stopped")
    run.add_argument("--stall", type=float, default=STAGE_STALL_S, help="seconds without output or CPU progress (0 disables)")
    run.add_argument(
        "--nice",
        type=int,
        default=0,
        help="raise the test processes' niceness by this much (default 0 leaves it)",
    )
    run.add_argument("--pytest-args", default="", help="extra arguments for every stage's pytest, as one string")
    run.add_argument("paths", nargs="+", metavar="PATH")
    args = parser.parse_args(argv)
    if args.command == "run":
        return _run(args, machine)
    repo = Path(args.repo).resolve()
    cache = os.environ.get("GATE_RUN_CACHE")
    selected = (
        shared(repo, Path(cache), lambda: build(repo, os.environ), env=os.environ)
        if cache and args.command != "packages" and not args.all and not getattr(args, "reach", None)
        else None
    )
    if args.command == "packages":
        names = (
            sorted(workspace(repo)[0])
            if args.all
            else package_names(repo, Path(cache), lambda: discover(repo).packages, env=os.environ)
            if cache
            else sorted(affected_packages(repo, changed_files(repo), lambda: _lock(repo)))
        )
        sys.stdout.write("".join(f"{name}\n" for name in names))
        return 0
    if args.reach:
        rows = reach(repo, args.reach)
        for sha, files, suites in rows:
            sys.stdout.write(f"{sha} files={files} suites={suites}\n")
        sizes = sorted(suites for _, _, suites in rows)
        median, top = (sizes[len(sizes) // 2], sizes[-1]) if sizes else (0, 0)
        sys.stdout.write(f"commits={len(rows)} median={median} max={top} of {len(workspace(repo)[0])} packages\n")
        return 0
    changed = selected.changed if selected is not None else [] if args.all else changed_files(repo)
    paths = (
        [path for path, _ in selected.suites]
        if selected is not None
        else everything(repo)
        if args.all
        else affected(repo, changed, lambda: _lock(repo))
    )
    if args.explain:
        sys.stderr.write(explain_line(changed) + "\n")
    if not args.all and (alarm := wide_alarm(repo, paths)) is not None:
        named = wideners(repo, changed) if changed else []
        more = " and more" if len(named) > 5 else ""
        fix = "commit, ignore or remove it, or map it in [tool.gate-runner.python]"
        why = f" -- widened by {', '.join(named[:5])}{more}: {fix}" if named else ""
        sys.stderr.write(f"gate-runner-python: {alarm}{why}\n")
    keyed = selected.suites if selected is not None else plan(repo, paths, env=os.environ) if args.plan else []
    lines = [f"{path}\t{key}" for path, key in keyed] if args.plan else paths
    sys.stdout.write("".join(f"{line}\n" for line in lines))
    return 0
