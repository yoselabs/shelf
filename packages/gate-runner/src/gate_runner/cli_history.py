"""`gate-runner history`: the slowest steps and one step's trend, read from the timing history (`gate_runner.history`)."""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import TYPE_CHECKING

from gate_runner.history import read, top_steps, trend
from gate_runner.runlog import roots

if TYPE_CHECKING:
    import argparse

__all__ = ["history_parser", "run_history"]


def history_parser(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    hp = sub.add_parser("history", help="the slowest gate steps over every kept run, and one step's trend")
    hp.add_argument("--repo", default=".", help="the repo whose gate history is read (default: here)")
    hp.add_argument("--top", type=int, default=5, help="how many steps to list (default 5)")
    hp.add_argument("--step", help="print this step's seconds in each run, oldest first")


def run_history(args: argparse.Namespace) -> int:
    rows = next((found for root in roots(Path(args.repo).resolve(), os.environ) if (found := read(root))), list[dict[str, object]]())
    if not rows:
        sys.stdout.write("no gate history yet\n")
        return 0
    if args.step:
        seconds = trend(rows, args.step)
        sys.stdout.write(f"{args.step}: {len(seconds)} runs, seconds oldest first: {' '.join(map(str, seconds))}\n")
        return 0
    for name, mean, runs in top_steps(rows, args.top):
        sys.stdout.write(f"{name} {mean:.0f}s mean over {runs} runs\n")
    return 0
