from __future__ import annotations

import subprocess
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Iterable, Iterator
    from pathlib import Path

_BASES = ("origin/HEAD", "origin/main", "origin/master", "main", "master")
_SPELLINGS = ("refs/{}", "refs/tags/{}", "refs/heads/{}", "refs/remotes/{}", "refs/remotes/{}/HEAD")
_TIMEOUT = 120
_BLOB_HEADER_FIELDS = 3


def read(repo: Path, *args: str, stdin: bytes | None = None) -> bytes | None:
    done = subprocess.run(["git", *args], cwd=repo, input=stdin, capture_output=True, check=False, timeout=_TIMEOUT)
    return done.stdout if done.returncode == 0 else None


def base_of(repo: Path) -> str | None:
    spelled = {name: [spelling.format(name) for spelling in _SPELLINGS] for name in _BASES}
    listed = read(repo, "for-each-ref", "--format=%(refname)", *(ref for refs in spelled.values() for ref in refs))
    known = set((listed or b"").decode().split())
    present = [name for name, refs in spelled.items() if listed is None or not known.isdisjoint(refs)]
    for ref in (*present, "@{upstream}"):
        if found := read(repo, "merge-base", "HEAD", ref):
            return found.decode().strip()
    return None


def _changes(out: bytes | None) -> Iterator[tuple[str, str, str]]:
    fields = (out or b"").decode(errors="surrogateescape").split("\0")
    i = 0
    while i < len(fields) - 1:
        status = fields[i].lstrip("\n")
        old = fields[i + 1]
        yield status, old, fields[i + 2] if status.startswith("R") else old
        i += 3 if status.startswith("R") else 2


def _historical_renames(repo: Path, base: str, working: dict[str, str]) -> dict[str, str]:
    listed = read(repo, "ls-tree", "-r", "--name-only", "-z", base)
    paths = set((listed or b"").decode(errors="surrogateescape").split("\0")) - {""}
    origins = {path: path for path in paths}
    out = read(
        repo,
        "log",
        "--reverse",
        "--topo-order",
        "--format=",
        "--name-status",
        "-z",
        "--find-renames=100%",
        "--diff-filter=ADR",
        f"{base}..HEAD",
    )
    for status, old, new in _changes(out):
        origin = origins.pop(old, None)
        if status == "R100" and origin is not None:
            origins[new] = origin
    for new, old in working.items():
        origin = origins.pop(old, None)
        if origin is not None:
            origins[new] = origin
    return {
        new: old
        for new, old in origins.items()
        if new not in paths and not (repo / old).exists() and not (repo / old).is_symlink() and (repo / new).is_file()
    }


def renamed(repo: Path, base: str) -> dict[str, str]:
    out = read(repo, "diff", "-M", "-z", "--name-status", "--relative", base)
    found = {new: old for status, old, new in _changes(out) if status.startswith("R")}
    if base != "HEAD":
        working = renamed(repo, "HEAD")
        found.update({new: found.get(old, old) for new, old in working.items()})
        historical = _historical_renames(repo, base, working)
        moved = set(historical.values())
        found = {new: old for new, old in found.items() if old not in moved}
        found.update(historical)
    return found


def filled_paths_at(repo: Path, commit: str) -> tuple[str, ...]:
    listed = read(repo, "ls-tree", "-r", "-l", "-z", commit)
    if listed is None:
        message = f"git cannot list the files at {commit}"
        raise ValueError(message)
    entries = (entry.partition("\t") for entry in listed.decode(errors="surrogateescape").split("\0") if entry)
    return tuple(name for meta, _, name in entries if meta.split()[-1] != "0")


def blobs(repo: Path, commit: str, paths: Iterable[str]) -> Iterator[tuple[str, bytes]]:
    wanted = sorted(paths)
    if not wanted:
        return
    out = read(repo, "cat-file", "--batch", stdin="".join(f"{commit}:./{p}\n" for p in wanted).encode(errors="surrogateescape"))
    rest = out or b""
    for path in wanted:
        header, _, rest = rest.partition(b"\n")
        parts = header.split()
        if len(parts) != _BLOB_HEADER_FIELDS or not parts[2].isdigit():
            continue
        size = int(parts[2])
        yield path, rest[:size]
        rest = rest[size + 1 :]


def file_at(repo: Path, commit: str, path: str) -> str | None:
    out = read(repo, "show", f"{commit}:./{path}")
    return None if out is None else out.decode("utf-8")
