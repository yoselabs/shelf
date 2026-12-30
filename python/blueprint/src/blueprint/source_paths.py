from __future__ import annotations

import subprocess
from collections import Counter
from pathlib import PurePosixPath
from typing import TYPE_CHECKING

from blueprint import code_files, escape_scan, listing
from blueprint.tools.languages import ENDINGS

if TYPE_CHECKING:
    from collections.abc import Iterable
    from pathlib import Path

    from blueprint.escape_scan import Key

RECORD = ".config/source-paths.json"
PREFIX = "source-"
_CODE = {*ENDINGS, ".vue", ".svelte"}
_LINK = "120000"
_TIMEOUT = 120


def _git(repo: Path, *args: str) -> bytes:
    done = subprocess.run(["git", *args], cwd=repo, capture_output=True, check=False, timeout=_TIMEOUT)
    if done.returncode:
        message = "git cannot list source paths"
        raise ValueError(message)
    return done.stdout


def _folder(path: str, head: bytes) -> bool:
    return not code_files.FIXTURE_FOLDERS.isdisjoint(PurePosixPath(path).parts) and (
        PurePosixPath(path).suffix in _CODE or head.startswith(b"#!")
    )


def _link(target: str) -> str:
    encoded = PurePosixPath(target).as_posix().encode(errors="surrogateescape")
    return f"source-link:{encoded.hex()}"


def measure(repo: Path, files: listing.FileListing | None = None) -> Counter[Key]:
    files = files or listing.parse(_git(repo, *listing.LS_FILES).decode(errors="surrogateescape"))
    paths = code_files.authored(list(files.visible), repo)
    outputs = tuple(f"{folder}/" for folder in code_files.built(repo))
    found: Counter[Key] = Counter()
    for rel in sorted(set(paths)):
        if rel.startswith(outputs):
            continue
        path = repo / rel
        suffix = PurePosixPath(rel).suffix
        if path.is_symlink():
            if suffix in _CODE or not suffix or path.is_dir() or (path.is_file() and path.stat().st_mode & 0o111):
                found[_link(path.readlink().as_posix()), rel] = 1
        elif not code_files.FIXTURE_FOLDERS.isdisjoint(PurePosixPath(rel).parts) and path.is_file():
            head = b""
            if suffix not in _CODE and (not suffix or path.stat().st_mode & 0o111):
                with path.open("rb") as handle:
                    head = handle.read(256)
            if _folder(rel, head):
                found["source-folder", rel] = 1
    return found


def at_commit(repo: Path, commit: str, paths: Iterable[str]) -> Counter[Key]:
    wanted = set(code_files.authored(list(paths), repo))
    entries = _git(repo, "ls-tree", "-r", "-z", commit).decode(errors="surrogateescape").split("\0")
    modes = {path: meta.split()[0] for entry in entries if entry for meta, _, path in [entry.partition("\t")] if path in wanted}
    found: Counter[Key] = Counter()
    for path, data in escape_scan.blobs(repo, commit, modes):
        if modes[path] == _LINK:
            found[_link(data.decode(errors="surrogateescape")), path] = 1
        elif (PurePosixPath(path).suffix in _CODE or not PurePosixPath(path).suffix or modes[path] == "100755") and _folder(
            path, data[:256]
        ):
            found["source-folder", path] = 1
    return found
