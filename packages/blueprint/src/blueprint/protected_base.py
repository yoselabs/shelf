from __future__ import annotations

import posixpath
import re
import subprocess
import sys
import tomllib
from typing import TYPE_CHECKING

from blueprint import config, guard_args, protected, values

if TYPE_CHECKING:
    from collections.abc import Sequence
    from pathlib import Path

_TIMEOUT = 600.0
BASE, CANDIDATE = "--base", "--candidate"
EXIT_REFUSED, EXIT_UNKNOWN = 1, 2
_JUSTFILES = ("justfile", "Justfile", ".justfile")
_IMPORT = re.compile(r"""^\s*(?:import|mod)\??\s+(?:\w+\s+)?(['"])(?P<path>[^'"]+)\1""", re.MULTILINE)


class Unknown(Exception):
    """Git cannot say what the base holds or what changed: the caller refuses."""


def _git(repo: Path, *args: str) -> str:
    done = subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True, check=False, timeout=_TIMEOUT)
    if done.returncode != 0:
        message = f"git {args[0]} failed: {done.stderr.strip()}"
        raise Unknown(message)
    return done.stdout


def commit_of(repo: Path, ref: str) -> str:
    if not ref or ref.startswith("-"):
        message = f"not a usable ref: {ref!r}"
        raise Unknown(message)
    return _git(repo, "rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}").strip()


def read_at(repo: Path, commit: str, name: str) -> str | None:
    probe = subprocess.run(["git", "cat-file", "-e", f"{commit}:{name}"], cwd=repo, capture_output=True, check=False, timeout=_TIMEOUT)
    return _git(repo, "show", f"{commit}:{name}") if probe.returncode == 0 else None


def recipes_at(repo: Path, commit: str) -> list[str]:
    """The justfile and every file it imports, transitively, as the base spells them."""
    root = next((name for name in _JUSTFILES if read_at(repo, commit, name) is not None), None)
    if root is None:
        message = "the base has no justfile"
        raise Unknown(message)
    found, queue = [root], [root]
    while queue:
        current = queue.pop()
        text = read_at(repo, commit, current) or ""
        for match in _IMPORT.finditer(text):
            target = posixpath.normpath(posixpath.join(posixpath.dirname(current), match["path"]))
            if target not in found and not posixpath.isabs(target):
                found.append(target)
                queue.append(target)
    return found


def patterns_at(repo: Path, commit: str) -> list[str]:
    found = recipes_at(repo, commit)
    for name in config.STATE_FILES:
        text = read_at(repo, commit, name)
        if text:
            found += values.patterns(config.parse_state(tomllib.loads(text))[0], name)
    return found


def changed_between(repo: Path, base: str, candidate: str) -> list[str]:
    listed = _git(repo, "diff-tree", "-r", "-z", "--name-only", "--no-renames", base, candidate)
    return sorted({item for item in listed.split("\0") if item})


def refusals(repo: Path, base: str, candidate: str, approved: frozenset[str] = frozenset()) -> list[str]:
    """What the candidate changed that the base says judges it. Raises Unknown when git cannot say."""
    base_commit, candidate_commit = commit_of(repo, base), commit_of(repo, candidate)
    patterns = patterns_at(repo, base_commit)
    return protected.problems(changed_between(repo, base_commit, candidate_commit), patterns, approved)


def main(argv: Sequence[str]) -> int:
    try:
        repo, given = guard_args.parse(argv, options=(BASE, CANDIDATE, guard_args.APPROVED))
        approved = frozenset(p for p in given.get(guard_args.APPROVED, "").split(",") if p)
        found = refusals(repo, given.get(BASE, ""), given.get(CANDIDATE, ""), approved)
    except (Unknown, subprocess.SubprocessError, OSError, ValueError) as error:
        sys.stderr.write(f"protected-base: refused, cannot judge the candidate: {error}\n")
        return EXIT_UNKNOWN
    for line in found:
        sys.stderr.write(f"protected-base: {line}\n")
    return EXIT_REFUSED if found else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
