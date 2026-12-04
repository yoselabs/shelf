"""The `protected` gate step: a file that judges the agent's work is not in the change unless the owner approved it.

`[[protected]]` in `.config/blueprint.toml` lists the files (fnmatch patterns on the whole path, `*` crosses `/`): snapshots, digests,
exception lists, pins, the caps. The state file holding the list is always protected too, so the list cannot be shortened by the
change it would have stopped. The step names every protected path that differs from the upstream merge-base (committed, staged,
unstaged, untracked, or deleted) and fails.

Approval is never in the diff an agent writes: the owner runs the gate with `BLUEPRINT_PROTECTED_APPROVED=<path>,<path>` naming each
file they accept (exactly, no pattern), or merges the change. When git cannot say what changed (no upstream, no repo) the step fails:
unknown is not zero. Exit codes: 0 clean, 1 a protected file changed, 2 the change set is unknown.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from fnmatch import fnmatchcase
from pathlib import Path

from blueprint import values

APPROVED_ENV = "BLUEPRINT_PROTECTED_APPROVED"
_TIMEOUT = 600.0  # seconds one git call may take


def _git(repo: Path, *args: str) -> list[str] | None:
    done = subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True, check=False, timeout=_TIMEOUT)
    return [item.strip() for item in done.stdout.split("\0") if item.strip()] if done.returncode == 0 else None


def changed(repo: Path) -> list[str] | None:
    """Paths (relative to `repo`) that differ from the upstream merge-base, deleted ones included; None when git cannot say."""
    base = _git(repo, "merge-base", "HEAD", "@{upstream}")
    if not base:
        return None
    tracked = _git(repo, "diff", "-z", "--name-only", "--no-renames", "--relative", base[0].strip())
    untracked = _git(repo, "ls-files", "-z", "--others", "--exclude-standard")
    if tracked is None or untracked is None:
        return None
    return sorted({*tracked, *untracked})


def problems(paths: list[str], patterns: list[str], approved: frozenset[str]) -> list[str]:
    """One line per changed path a pattern protects and the owner has not named."""
    return [
        f"{path}: protected (it judges the agent's work); the owner changes it, or approves it with {APPROVED_ENV}={path}"
        for path in paths
        if path not in approved and any(fnmatchcase(path, pattern) for pattern in patterns)
    ]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, required=True)
    repo = parser.parse_args(argv).repo
    patterns = values.protected_paths(repo)
    if not patterns:
        sys.stdout.write("protected: no [[protected]] declared\n")
        return 0
    paths = changed(repo)
    if paths is None:
        sys.stderr.write("protected: git cannot say what changed (no upstream branch or not a git repo); set an upstream\n")
        return 2
    approved = frozenset(p for p in os.environ.get(APPROVED_ENV, "").split(",") if p)
    found = problems(paths, patterns, approved)
    for line in found:
        sys.stderr.write(f"protected: {line}\n")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
