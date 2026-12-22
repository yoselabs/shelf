"""`gate-runner capped --max-rss-mb N -- CMD...`: run CMD, stop its whole process tree when its resident set passes the cap.

The limit is stream-proc's `max_rss` (the child and everything under it, read from the process table), so a step that balloons
(a type checker, a bundler) fails with a named reason instead of taking the box down. Exit: CMD's own code, 1 over the cap or stopped
by a signal, 2 usage or no process table to measure with.
"""

from __future__ import annotations

import argparse
import sys
from typing import TYPE_CHECKING

from gate_runner.runner import CappedError, run_capped_tree

if TYPE_CHECKING:
    from collections.abc import Sequence

__all__ = ["capped_parser", "run_capped"]

_MB = 1024 * 1024


def _out(text: str) -> None:
    sys.stdout.write(text)


def _err(text: str) -> None:
    sys.stderr.write(text)


def capped_parser(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    """The `capped` verb's flags."""
    cp = sub.add_parser("capped", help="run a command, stopping its process tree when its resident set passes a cap")
    cp.add_argument("--max-rss-mb", type=int, required=True, help="megabytes of resident memory the command and its children may hold")
    cp.add_argument("cmd", nargs=argparse.REMAINDER, metavar="-- CMD")


def run_capped(args: argparse.Namespace) -> int:
    """Run the command under the cap; the exit code."""
    cmd: Sequence[str] = args.cmd[1:] if args.cmd[:1] == ["--"] else args.cmd
    if not cmd or args.max_rss_mb < 1:
        sys.stderr.write("capped: want --max-rss-mb N (1 or more) and a command after `--`\n")
        raise SystemExit(2)
    try:
        result = run_capped_tree(cmd, max_rss=args.max_rss_mb * _MB, out=_out, err=_err)
    except CappedError as error:
        sys.stderr.write(f"capped: {error}\n")
        return 2
    if result.over_cap:
        sys.stderr.write(
            f"capped: the process tree of `{' '.join(cmd)}` went over max-rss-mb = {args.max_rss_mb} after {result.secs:.0f}s "
            "and was stopped. "
            "Raise max-rss-mb in [[tool.blueprint.gate.step]] only if the step truly needs it\n"
        )
        return 1
    return result.returncode if result.returncode is not None else 1
