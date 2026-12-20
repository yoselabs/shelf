#!/usr/bin/env python3
"""The repo's git worktrees, and the merged, clean, unused ones removed on an approved digest: `just worktrees [prune [--approve DIGEST]]`.

Agents leave worktrees behind (83 under shelf on 2026-12-20). Each line says: branch, merged into the base (origin/main), clean (no
change, no untracked file), in-use (a live process has its cwd inside, from `lsof`; when lsof cannot answer every worktree counts as in
use), and age (days since the last commit). `prune` lists what it would remove and the digest of that list; the same command with
`--approve DIGEST` removes it, and a digest that no longer matches (the worktrees moved) removes nothing. Never removed: the main
checkout, the current worktree, a locked or missing one, one that is dirty, unmerged, in use or younger than `--min-age-days` (a
worktree just cut from main looks merged). Removal is `git worktree remove` without force, the branch goes by `git branch -d` and
only for a branch checked as merged. Stdlib only.
"""

from __future__ import annotations

import argparse
import hashlib
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Sequence

GIT_TIMEOUT = 120.0  # seconds one git call may take
LSOF_TIMEOUT = 60.0  # seconds lsof may take over every process
DAY = 86400
DIGEST_LENGTH = 12
DEFAULT_MIN_AGE = 1.0


@dataclass(frozen=True)
class Entry:
    path: Path
    head: str
    branch: str | None
    locked: bool
    missing: bool
    merged: bool
    clean: bool
    in_use: bool
    age_days: int
    role: str  # "main", "current" or ""


def _git(repo: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True, check=False, timeout=GIT_TIMEOUT)


def _blocks(listing: str) -> list[dict[str, str]]:
    """`git worktree list --porcelain` as one dict per worktree (a bare flag maps to an empty string)."""
    out: list[dict[str, str]] = []
    for chunk in listing.strip().split("\n\n"):
        fields = {}
        for line in chunk.splitlines():
            key, _, value = line.partition(" ")
            fields[key] = value
        if fields:
            out.append(fields)
    return out


def process_cwds() -> list[Path] | None:
    """The working directory of every process lsof can see; None when lsof cannot answer."""
    try:
        done = subprocess.run(["lsof", "-a", "-d", "cwd", "-Fn"], capture_output=True, text=True, check=False, timeout=LSOF_TIMEOUT)
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return None
    if done.returncode > 1:  # 1 is lsof's "nothing matched"
        return None
    return [Path(line[1:]) for line in done.stdout.splitlines() if line.startswith("n/")]


def _inside(path: Path, root: Path) -> bool:
    return path == root or root in path.parents


def survey(repo: Path, base: str, now: float) -> tuple[list[Entry], bool]:
    """Every worktree of `repo` judged. The flag is False when lsof could not say what is in use."""
    here = Path(_git(repo, "rev-parse", "--show-toplevel").stdout.strip() or repo).resolve()
    cwds = process_cwds()
    resolved: list[Path] = [] if cwds is None else [cwd.resolve() for cwd in cwds if cwd.exists()]
    entries = []
    for index, block in enumerate(_blocks(_git(repo, "worktree", "list", "--porcelain").stdout)):
        path = Path(block["worktree"]).resolve()
        head = block.get("HEAD", "")
        missing = "prunable" in block or not path.exists()
        probe = path if not missing else repo
        merged = bool(head) and _git(probe, "merge-base", "--is-ancestor", head, base).returncode == 0
        clean = not missing and not _git(path, "status", "--porcelain").stdout.strip()
        stamp = _git(probe, "log", "-1", "--format=%ct", head).stdout.strip() if head else ""
        entries.append(
            Entry(
                path=path,
                head=head,
                branch=block["branch"].removeprefix("refs/heads/") if "branch" in block else None,
                locked="locked" in block,
                missing=missing,
                merged=merged,
                clean=clean,
                in_use=cwds is None or any(_inside(cwd, path) for cwd in resolved),
                age_days=int((now - int(stamp)) // DAY) if stamp.isdigit() else 0,
                role="main" if index == 0 else ("current" if path == here else ""),
            )
        )
    return entries, cwds is not None


def removable(entries: Sequence[Entry], min_age: float) -> list[Entry]:
    return [
        e
        for e in entries
        if not e.role and not e.locked and not e.missing and e.merged and e.clean and not e.in_use and e.age_days >= min_age
    ]


def digest_of(chosen: Sequence[Entry]) -> str:
    rows = sorted(f"{e.path}\t{e.branch}\t{e.head}" for e in chosen)
    return hashlib.sha256("\n".join(rows).encode()).hexdigest()[:DIGEST_LENGTH]


def _line(e: Entry) -> str:
    skip = e.role or ("locked" if e.locked else "missing" if e.missing else "")
    yes = {True: "yes", False: "no"}
    return f"{e.branch or '(detached)'}  merged={yes[e.merged]} clean={yes[e.clean]} in-use={yes[e.in_use]} age={e.age_days}d  {e.path}" + (
        f"  [{skip}]" if skip else ""
    )


def _prune(repo: Path, chosen: Sequence[Entry], approved: str | None, command: str) -> int:
    if not chosen:
        print("nothing to prune: no worktree is merged, clean, unused and old enough")
        return 0
    digest = digest_of(chosen)
    if approved is None:
        print(f"would remove {len(chosen)} worktree(s), digest {digest}:")
        print("\n".join(f"  {e.path}" + (f"  (branch {e.branch})" if e.branch else "") for e in chosen))
        print(f"approve with: {command} --approve {digest}")
        return 0
    if approved != digest:
        print(f"worktrees: the digest {approved} does not match the list now ({digest}); nothing removed, review it again", file=sys.stderr)
        return 1
    failed = 0
    for e in chosen:
        gone = _git(repo, "worktree", "remove", str(e.path))
        if gone.returncode != 0:
            failed += 1
            print(f"kept {e.path}: {gone.stderr.strip()}")
            continue
        print(f"removed {e.path}")
        if e.branch:
            dropped = _git(repo, "branch", "-d", e.branch)
            print(f"  branch {e.branch}: " + ("deleted" if dropped.returncode == 0 else f"kept ({dropped.stderr.strip()})"))
    return 1 if failed else 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="worktrees", description="List git worktrees; prune the merged, clean, unused ones on an approved digest."
    )
    parser.add_argument("--repo", type=Path, default=Path.cwd(), help="a checkout or worktree of the repo (default: here)")
    parser.add_argument("--base", default="origin/main", help="what a worktree's HEAD must be part of to count as merged")
    parser.add_argument("--min-age-days", type=float, default=DEFAULT_MIN_AGE, help="the youngest worktree prune may remove")
    sub = parser.add_subparsers(dest="verb")
    prune = sub.add_parser("prune", help="list the removable worktrees and the digest; remove them with --approve DIGEST")
    prune.add_argument("--approve", metavar="DIGEST", help="the digest the listing printed")
    args = parser.parse_args(argv)
    entries, known = survey(args.repo, args.base, time.time())
    if not known:
        print("worktrees: lsof could not say what is in use; every worktree counts as in use", file=sys.stderr)
    if args.verb != "prune":
        print("\n".join(_line(e) for e in entries))
        return 0
    command = (
        "just worktrees prune" if args.min_age_days == DEFAULT_MIN_AGE else f"just worktrees --min-age-days {args.min_age_days:g} prune"
    )
    return _prune(args.repo, removable(entries, args.min_age_days), args.approve, command)


if __name__ == "__main__":
    sys.exit(main())
