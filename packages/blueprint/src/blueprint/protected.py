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
_TIMEOUT = 600.0
_DEFAULT_BRANCHES = tuple(f"refs/remotes/origin/{name}" for name in ("HEAD", "main", "master"))


def _git(repo: Path, *args: str) -> list[str] | None:
    done = subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True, check=False, timeout=_TIMEOUT)
    return [item.strip() for item in done.stdout.split("\0") if item.strip()] if done.returncode == 0 else None


def base_of(repo: Path) -> str | None:
    found = _git(repo, "merge-base", "HEAD", "@{upstream}")
    return found[0] if found else None


def widest_base_of(repo: Path) -> str | None:
    listed = _git(repo, "for-each-ref", "--format=%(refname)", *_DEFAULT_BRANCHES)
    if not listed:
        return base_of(repo)
    default = listed[0].splitlines()[0]
    found = _git(repo, "merge-base", "--octopus", "HEAD", "@{upstream}", default) or _git(repo, "merge-base", "HEAD", default)
    return found[0] if found else None


def changed(repo: Path, base: str) -> list[str] | None:
    tracked = _git(repo, "diff", "-z", "--name-only", "--no-renames", "--relative", base)
    untracked = _git(repo, "ls-files", "-z", "--others", "--exclude-standard")
    if tracked is None or untracked is None:
        return None
    return sorted({*tracked, *untracked})


def at_base(repo: Path, base: str) -> list[str]:
    found: list[str] = []
    for name in config.STATE_FILES:
        text = _git(repo, "show", f"{base}:./{name}")
        if text:
            found += values.patterns(config.parse_state(tomllib.loads(text[0]))[0], name)
    return found


def problems(paths: list[str], patterns: list[str], approved: frozenset[str]) -> list[str]:
    patterns = [posixpath.normpath(p) for p in patterns]
    return [
        f"{path}: protected (it judges the agent's work); the owner changes it, or approves it with {APPROVED_ENV}={path}"
        for path in paths
        if path not in approved and any(fnmatchcase(path, pattern) for pattern in patterns)
    ]


def main(argv: Sequence[str]) -> int:
    repo, given = guard_args.parse(argv, options=(guard_args.APPROVED,))
    upstream = base_of(repo)
    bases = list(dict.fromkeys([upstream, widest_base_of(repo) or upstream])) if upstream else []
    found_changes = [changed(repo, base) for base in bases]
    if not bases or None in found_changes:
        sys.stderr.write("protected: git cannot say what changed (no upstream branch or not a git repo); set an upstream\n")
        return 2
    paths = sorted({path for listed in found_changes for path in listed or ()})
    patterns = [*dict.fromkeys([*values.protected_paths(repo), *(p for base in bases for p in at_base(repo, base))])]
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
