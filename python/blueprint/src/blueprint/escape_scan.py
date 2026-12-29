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

_BASES = ("origin/HEAD", "origin/main", "origin/master", "main", "master")
_SPELLINGS = ("refs/{}", "refs/tags/{}", "refs/heads/{}", "refs/remotes/{}", "refs/remotes/{}/HEAD")
_TIMEOUT = 120
_LINK = "120000"

Key = tuple[str, str]


def _git(repo: Path, *args: str, stdin: bytes | None = None) -> bytes | None:
    done = subprocess.run(["git", *args], cwd=repo, input=stdin, capture_output=True, check=False, timeout=_TIMEOUT)
    return done.stdout if done.returncode == 0 else None


def base_of(repo: Path) -> str | None:
    spelled = {name: [spelling.format(name) for spelling in _SPELLINGS] for name in _BASES}
    listed = _git(repo, "for-each-ref", "--format=%(refname)", *(ref for refs in spelled.values() for ref in refs))
    known = set((listed or b"").decode().split())
    present = [name for name, refs in spelled.items() if listed is None or not known.isdisjoint(refs)]
    for ref in (*present, "@{upstream}"):
        if found := _git(repo, "merge-base", "HEAD", ref):
            return found.decode().strip()
    return None


def _counted(path: str, data: bytes) -> Counter[Key]:
    text = data.decode("utf-8-sig", errors="replace")  # lossy-ok: detect
    return Counter((rule, path) for rule in rules(comments(path, text)))


def measure(repo: Path, files: listing.FileListing | None = None) -> Counter[Key]:
    done = subprocess.run(
        ["git", "grep", "--untracked", "-a", "-l", "-z", "-i", "-E", CANDIDATES, "--", "."],
        cwd=repo,
        capture_output=True,
        check=False,
        timeout=_TIMEOUT,
    )
    if done.returncode not in {0, 1}:
        message = f"git grep failed: {done.stderr.decode(errors='replace').strip()}"  # lossy-ok: display
        raise ValueError(message)
    out: Counter[Key] = Counter()
    for name in done.stdout.decode(errors="surrogateescape").split("\0"):
        if name and (repo / name).is_file() and not (repo / name).is_symlink():
            out += _counted(name, (repo / name).read_bytes())
    return out + _linked_code(repo, files)


def _linked_code(repo: Path, files: listing.FileListing | None) -> Counter[Key]:
    out: Counter[Key] = Counter()
    if files is None:
        files = listing.parse((_git(repo, *listing.LS_FILES) or b"").decode(errors="surrogateescape"))
    for name in sorted([p for p, mode in files.modes.items() if mode == _LINK] + list(files.untracked)):
        link = repo / name
        if not link.is_symlink() or not link.is_file():
            continue
        data = link.read_bytes()
        start = data[:200].decode("utf-8-sig", errors="replace")  # lossy-ok: detect
        if family(name, start) != family(str(link.resolve()), start):
            out += _counted(name, data)
    return out


def renamed(repo: Path, base: str) -> dict[str, str]:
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
    if base != "HEAD":
        found.update({new: found.get(old, old) for new, old in renamed(repo, "HEAD").items()})
    return found


def filled_paths_at(repo: Path, commit: str) -> tuple[str, ...]:
    listed = _git(repo, "ls-tree", "-r", "-l", "-z", commit)
    if listed is None:
        message = f"git cannot list the files at {commit}"
        raise ValueError(message)
    entries = (entry.partition("\t") for entry in listed.decode(errors="surrogateescape").split("\0") if entry)
    return tuple(name for meta, _, name in entries if meta.split()[-1] != "0")


def blobs(repo: Path, commit: str, paths: Iterable[str]) -> Iterator[tuple[str, bytes]]:
    wanted = sorted(paths)
    if not wanted:
        return
    out = _git(repo, "cat-file", "--batch", stdin="".join(f"{commit}:./{p}\n" for p in wanted).encode(errors="surrogateescape"))
    rest = out or b""
    for path in wanted:
        header, _, rest = rest.partition(b"\n")
        parts = header.split()
        if len(parts) != 3 or not parts[2].isdigit():
            continue
        size = int(parts[2])
        yield path, rest[:size]
        rest = rest[size + 1 :]


def at_commit(repo: Path, commit: str, paths: Iterable[str]) -> Counter[Key]:
    found: Counter[Key] = Counter()
    for path, data in blobs(repo, commit, paths):
        found += _counted(path, data)
    return found


def file_at(repo: Path, commit: str, path: str) -> str | None:
    out = _git(repo, "show", f"{commit}:./{path}")
    return None if out is None else out.decode("utf-8")
