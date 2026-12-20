#!/usr/bin/env python3
"""Merge several branches into one integration branch, then run the preflight: `just integrate BRANCH...`.

Merging three agent branches by hand produced private-name collisions found only after a 10 minute gate (2026-12-20). This does the
manual loop: each branch is merged with `git merge --no-ff --no-commit --no-edit` and a clean merge is committed at once. A conflict
stops the run with the merge left open, the conflicting files and the exact next commands; nothing is auto-resolved and nothing is
pushed. After the last merge `just preflight` (the gate's quick steps) runs and its result is printed.

It refuses a dirty tree or a detached HEAD, and unknown branches, before touching anything. Off an `integrate/*` branch it starts one
from HEAD; on one it carries on there, which is how a run resumes after the owner resolved a conflict and committed. Stdlib only.
"""

from __future__ import annotations

import argparse
import shlex
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Sequence

GIT_TIMEOUT = 300.0  # seconds one git call may take
PREFLIGHT_TIMEOUT = 1800.0  # seconds the preflight may take; it is a minute in practice
PREFIX = "integrate/"
USAGE_ERROR = 2


def _git(repo: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True, check=False, timeout=GIT_TIMEOUT)


def _refusal(repo: Path, branches: Sequence[str]) -> str | None:
    """Why the run cannot start, or None."""
    if not _git(repo, "branch", "--show-current").stdout.strip():
        return "HEAD is detached; check out a branch first"
    if _git(repo, "status", "--porcelain").stdout.strip():
        return "the tree is dirty; commit or set the work aside first (a merge must start clean)"
    unknown = [name for name in branches if _git(repo, "rev-parse", "--verify", "-q", f"{name}^{{commit}}").returncode != 0]
    if unknown:
        return f"not a branch or commit here: {', '.join(unknown)}"
    return None


def _in_progress(repo: Path) -> bool:
    return _git(repo, "rev-parse", "-q", "--verify", "MERGE_HEAD").returncode == 0


def _conflict_report(repo: Path, branch: str, rest: Sequence[str]) -> list[str]:
    files = _git(repo, "diff", "--name-only", "--diff-filter=U").stdout.split()
    again = f"just integrate {' '.join(rest)}" if rest else "just preflight"
    return [
        f"conflict merging {branch}; the merge is left open, nothing was resolved for you. Conflicting files:",
        *(f"  {name}" for name in files),
        "next: edit the files, then",
        "  git add <files> && git commit --no-edit",
        f"  {again}",
        "or give the merge up: git merge --abort",
    ]


def merge_all(repo: Path, branches: Sequence[str], name: str) -> tuple[int, list[str]]:
    """Merge each branch in order. (exit code, lines to print); the code is 0 when every merge is in and committed."""
    refused = _refusal(repo, branches)
    if refused:
        return USAGE_ERROR, [f"integrate: {refused}"]
    here = _git(repo, "branch", "--show-current").stdout.strip()
    lines: list[str] = []
    if not here.startswith(PREFIX):
        made = _git(repo, "switch", "-c", name)
        if made.returncode != 0:
            return USAGE_ERROR, [f"integrate: cannot create {name}: {made.stderr.strip()}"]
        lines.append(f"on new branch {name} (from {here})")
    for index, branch in enumerate(branches):
        if _git(repo, "merge-base", "--is-ancestor", branch, "HEAD").returncode == 0:
            lines.append(f"{branch}: already merged, skipped")
            continue
        _git(repo, "merge", "--no-ff", "--no-commit", "--no-edit", branch)
        if not _in_progress(repo):
            return 1, [*lines, f"integrate: merging {branch} failed before it started: {_git(repo, 'status', '-sb').stdout.strip()}"]
        if _git(repo, "diff", "--name-only", "--diff-filter=U").stdout.strip():
            return 1, [*lines, *_conflict_report(repo, branch, branches[index + 1 :])]
        done = _git(repo, "commit", "--no-edit", "-q")
        if done.returncode != 0:
            return 1, [*lines, f"integrate: committing the merge of {branch} failed: {done.stderr.strip()}"]
        lines.append(f"{branch}: merged")
    return 0, lines


def preflight(repo: Path, command: str) -> tuple[int, list[str]]:
    """Run the preflight where the merges landed. (its exit code, the lines to print)."""
    try:
        done = subprocess.run(shlex.split(command), cwd=repo, capture_output=True, text=True, check=False, timeout=PREFLIGHT_TIMEOUT)
    except FileNotFoundError:
        return 127, [f"preflight: failed (cannot run {command!r})"]
    except subprocess.TimeoutExpired:
        return 124, [f"preflight: failed (no answer in {PREFLIGHT_TIMEOUT:.0f}s)"]
    shown = [line for line in (done.stdout + done.stderr).splitlines() if line.strip()]
    verdict = "preflight: passed" if done.returncode == 0 else f"preflight: failed (exit {done.returncode})"
    return done.returncode, [*shown, verdict]


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="integrate", description="Merge branches into an integration branch one at a time, stop at a conflict, run the preflight."
    )
    parser.add_argument("branches", nargs="+", metavar="BRANCH", help="branches to merge, in order")
    parser.add_argument("--repo", type=Path, default=Path.cwd(), help="the worktree to merge in (default: here)")
    parser.add_argument(
        "--name", default=f"{PREFIX}{datetime.now().astimezone().strftime('%Y%m%d-%H%M%S')}", help="integration branch to start"
    )
    parser.add_argument("--preflight", default="just preflight", help="the command run after the last merge")
    args = parser.parse_args(argv)
    code, lines = merge_all(args.repo, args.branches, args.name)
    stream = sys.stderr if code == USAGE_ERROR else sys.stdout
    print("\n".join(lines), file=stream)
    if code != 0:
        return code
    code, lines = preflight(args.repo, args.preflight)
    print("\n".join(lines))
    return code


if __name__ == "__main__":
    sys.exit(main())
