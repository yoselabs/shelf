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

import posixpath
import subprocess
import sys
import tomllib
from fnmatch import fnmatchcase
from typing import TYPE_CHECKING

from blueprint import config, guard_args, values

if TYPE_CHECKING:
    from collections.abc import Sequence
    from pathlib import Path

APPROVED_ENV = "BLUEPRINT_PROTECTED_APPROVED"
_TIMEOUT = 600.0  # seconds one git call may take


def _git(repo: Path, *args: str) -> list[str] | None:
    done = subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True, check=False, timeout=_TIMEOUT)
    return [item.strip() for item in done.stdout.split("\0") if item.strip()] if done.returncode == 0 else None


def base_of(repo: Path) -> str | None:
    """The upstream merge-base commit, or None when there is none."""
    found = _git(repo, "merge-base", "HEAD", "@{upstream}")
    return found[0] if found else None


def changed(repo: Path, base: str) -> list[str] | None:
    """Paths (relative to `repo`) that differ from `base`, deleted ones included; None when git cannot say."""
    tracked = _git(repo, "diff", "-z", "--name-only", "--no-renames", "--relative", base)
    untracked = _git(repo, "ls-files", "-z", "--others", "--exclude-standard")
    if tracked is None or untracked is None:
        return None
    return sorted({*tracked, *untracked})


def at_base(repo: Path, base: str) -> list[str]:
    """The patterns the state file declared at `base`: the change under judgement cannot shorten the list that judges it."""
    found: list[str] = []
    for name in config.STATE_FILES:
        text = _git(repo, "show", f"{base}:./{name}")
        if text:
            found += values.patterns(config.parse_state(tomllib.loads(text[0]))[0], name)
    return found


def problems(paths: list[str], patterns: list[str], approved: frozenset[str]) -> list[str]:
    """One line per changed path a pattern protects and the owner has not named."""
    patterns = [posixpath.normpath(p) for p in patterns]  # git's paths hold no `./` or `..`
    return [
        f"{path}: protected (it judges the agent's work); the owner changes it, or approves it with {APPROVED_ENV}={path}"
        for path in paths
        if path not in approved and any(fnmatchcase(path, pattern) for pattern in patterns)
    ]


def main(argv: Sequence[str]) -> int:
    """Judge the change; `--approved` carries the owner's `BLUEPRINT_PROTECTED_APPROVED`, which the just recipe reads."""
    repo, given = guard_args.parse(argv, options=(guard_args.APPROVED,))
    base = base_of(repo)
    paths = changed(repo, base) if base else None
    if base is None or paths is None:
        sys.stderr.write("protected: git cannot say what changed (no upstream branch or not a git repo); set an upstream\n")
        return 2
    patterns = [*dict.fromkeys([*values.protected_paths(repo), *at_base(repo, base)])]
    if not patterns:
        sys.stdout.write("protected: no [[protected]] declared\n")
        return 0
    approved = frozenset(p for p in given.get(guard_args.APPROVED, "").split(",") if p)
    found = problems(paths, patterns, approved)
    for line in found:
        sys.stderr.write(f"protected: {line}\n")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
