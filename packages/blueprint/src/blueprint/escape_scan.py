"""How many silencers each file holds, per rule: in the working tree, and in the base commit a record is judged against."""

from __future__ import annotations

import subprocess
from collections import Counter
from typing import TYPE_CHECKING

from blueprint import listing
from blueprint.tools.comments import comments, family
from blueprint.tools.silencers import CANDIDATES, rules

if TYPE_CHECKING:
    from collections.abc import Iterable, Iterator
    from pathlib import Path

# The branch every change merges into. The upstream of a pushed work branch holds the work itself, so it comes last.
_BASES = ("origin/HEAD", "origin/main", "origin/master", "main", "master", "@{upstream}")
_TIMEOUT = 120
_LINK = "120000"  # git's mode for a symbolic link

# `(rule, file)`
Key = tuple[str, str]


def _git(repo: Path, *args: str, stdin: bytes | None = None) -> bytes | None:
    """git's stdout, or None when it failed."""
    done = subprocess.run(["git", *args], cwd=repo, input=stdin, capture_output=True, check=False, timeout=_TIMEOUT)
    return done.stdout if done.returncode == 0 else None


def base_of(repo: Path) -> str | None:
    """The commit this work branched from the default branch at, or None when git cannot say."""
    for ref in _BASES:
        if found := _git(repo, "merge-base", "HEAD", ref):
            return found.decode().strip()
    return None


def _counted(path: str, data: bytes) -> Counter[Key]:
    text = data.decode("utf-8-sig", errors="replace")  # lossy-ok: detect: only ASCII markers are matched
    return Counter((rule, path) for rule in rules(comments(path, text)))


def measure(repo: Path, files: listing.FileListing | None = None) -> Counter[Key]:
    """Every silencer in the tracked and not-ignored files of the working tree."""
    done = subprocess.run(
        ["git", "grep", "--untracked", "-a", "-l", "-z", "-i", "-E", CANDIDATES, "--", "."],
        cwd=repo,
        capture_output=True,
        check=False,
        timeout=_TIMEOUT,
    )
    if done.returncode not in {0, 1}:  # 1: no file matches
        message = f"git grep failed: {done.stderr.decode(errors='replace').strip()}"  # lossy-ok: display: an error message
        raise ValueError(message)
    out: Counter[Key] = Counter()
    for name in done.stdout.decode(errors="surrogateescape").split("\0"):
        if name and (repo / name).is_file() and not (repo / name).is_symlink():
            out += _counted(name, (repo / name).read_bytes())
    return out + _linked_code(repo, files)


def _linked_code(repo: Path, files: listing.FileListing | None) -> Counter[Key]:
    """A linter follows a link: code linked under a name that reads in another language than its target is counted under that name."""
    out: Counter[Key] = Counter()
    if files is None:
        files = listing.parse((_git(repo, *listing.LS_FILES) or b"").decode(errors="surrogateescape"))
    for name in sorted([p for p, mode in files.modes.items() if mode == _LINK] + list(files.untracked)):
        link = repo / name
        if not link.is_symlink() or not link.is_file():
            continue
        data = link.read_bytes()
        start = data[:200].decode("utf-8-sig", errors="replace")  # lossy-ok: detect: only the shebang is read
        if family(name, start) != family(str(link.resolve()), start):
            out += _counted(name, data)
    return out


def renamed(repo: Path, base: str) -> dict[str, str]:
    """new path -> old path, for every file git sees renamed since `base` (tracked and staged files)."""
    out = _git(repo, "diff", "-M", "-z", "--name-status", "--relative", base)
    fields = (out or b"").decode(errors="surrogateescape").split("\0")
    found: dict[str, str] = {}
    i = 0
    while i < len(fields) - 1:
        if fields[i].startswith("R"):
            found[fields[i + 2]] = fields[i + 1]
            i += 3
        else:
            i += 2
    return found


def blobs(repo: Path, commit: str, paths: Iterable[str]) -> Iterator[tuple[str, bytes]]:
    """`(path, content)` of each of those paths present at `commit`. One git process for all of them."""
    wanted = sorted(paths)
    if not wanted:
        return
    out = _git(repo, "cat-file", "--batch", stdin="".join(f"{commit}:./{p}\n" for p in wanted).encode(errors="surrogateescape"))
    rest = out or b""
    for path in wanted:
        header, _, rest = rest.partition(b"\n")
        parts = header.split()
        if len(parts) != 3 or not parts[2].isdigit():  # `<name> missing`
            continue
        size = int(parts[2])
        yield path, rest[:size]
        rest = rest[size + 1 :]


def at_commit(repo: Path, commit: str, paths: Iterable[str]) -> Counter[Key]:
    """The silencers those paths held at `commit`; a path absent there holds none."""
    found: Counter[Key] = Counter()
    for path, data in blobs(repo, commit, paths):
        found += _counted(path, data)
    return found


def file_at(repo: Path, commit: str, path: str) -> str | None:
    """The text of `path` at `commit`, or None."""
    out = _git(repo, "show", f"{commit}:./{path}")
    return None if out is None else out.decode("utf-8")
