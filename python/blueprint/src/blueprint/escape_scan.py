from __future__ import annotations

import subprocess
from collections import Counter
from typing import TYPE_CHECKING

from blueprint import code_files, git_history, listing
from blueprint.git_history import base_of, blobs, file_at, filled_paths_at, renamed
from blueprint.tools.comments import comments, family
from blueprint.tools.silencers import CANDIDATES, rules

if TYPE_CHECKING:
    from collections.abc import Iterable
    from pathlib import Path

__all__ = ["Key", "at_commit", "base_of", "blobs", "file_at", "filled_paths_at", "judged_paths", "measure", "renamed"]
_TIMEOUT = 120
_LINK = "120000"

Key = tuple[str, str]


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
        files = listing.parse((git_history.read(repo, *listing.LS_FILES) or b"").decode(errors="surrogateescape"))
    for name in sorted(judged_paths(repo, [p for p, mode in files.modes.items() if mode == _LINK] + list(files.untracked))):
        link = repo / name
        if not link.is_symlink() or not link.is_file():
            continue
        data = link.read_bytes()
        start = data[:200].decode("utf-8-sig", errors="replace")  # lossy-ok: detect
        if family(name, start) != family(str(link.resolve()), start):
            out += _counted(name, data)
    return out


def at_commit(repo: Path, commit: str, paths: Iterable[str]) -> Counter[Key]:
    found: Counter[Key] = Counter()
    for path, data in blobs(repo, commit, code_files.authored(list(paths), repo)):
        found += _counted(path, data)
    return found
