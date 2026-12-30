from __future__ import annotations

import subprocess
from collections import Counter
from typing import TYPE_CHECKING

from blueprint import code_files, listing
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
    names = [name for name in done.stdout.decode(errors="surrogateescape").split("\0") if name]
    for name in judged_paths(repo, names):
        if name and (repo / name).is_file() and not (repo / name).is_symlink():
            out += _counted(name, (repo / name).read_bytes())
    return out + _linked_code(repo, files)


def judged_paths(repo: Path, paths: list[str]) -> list[str]:
    allowed = set(code_files.authored(paths, repo))
    if allowed == set(paths):
        return paths
    if base := base_of(repo):
        moved = renamed(repo, base)
        origins = set(code_files.authored(list(moved.values()), repo))
        allowed.update(new for new, old in moved.items() if old in origins)
    return [path for path in paths if path in allowed]


def _linked_code(repo: Path, files: listing.FileListing | None) -> Counter[Key]:
    out: Counter[Key] = Counter()
    if files is None:
        files = listing.parse((_git(repo, *listing.LS_FILES) or b"").decode(errors="surrogateescape"))
    for name in sorted(judged_paths(repo, [p for p, mode in files.modes.items() if mode == _LINK] + list(files.untracked))):
        link = repo / name
        if not link.is_symlink() or not link.is_file():
            continue
        data = link.read_bytes()
        start = data[:200].decode("utf-8-sig", errors="replace")  # lossy-ok: detect
        if family(name, start) != family(str(link.resolve()), start):
            out += _counted(name, data)
    return out


def _changes(out: bytes | None) -> Iterator[tuple[str, str, str]]:
    fields = (out or b"").decode(errors="surrogateescape").split("\0")
    i = 0
    while i < len(fields) - 1:
        status = fields[i].lstrip("\n")
        old = fields[i + 1]
        yield status, old, fields[i + 2] if status.startswith("R") else old
        i += 3 if status.startswith("R") else 2


def _historical_renames(repo: Path, base: str, working: dict[str, str]) -> dict[str, str]:
    listed = _git(repo, "ls-tree", "-r", "--name-only", "-z", base)
    paths = set((listed or b"").decode(errors="surrogateescape").split("\0")) - {""}
    origins = {path: path for path in paths}
    out = _git(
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
    out = _git(repo, "diff", "-M", "-z", "--name-status", "--relative", base)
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
    for path, data in blobs(repo, commit, code_files.authored(list(paths), repo)):
        found += _counted(path, data)
    return found


def file_at(repo: Path, commit: str, path: str) -> str | None:
    out = _git(repo, "show", f"{commit}:./{path}")
    return None if out is None else out.decode("utf-8")
