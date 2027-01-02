from __future__ import annotations

import posixpath
import subprocess
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path, PurePosixPath
from typing import TYPE_CHECKING

from blueprint import listing, sample_data
from blueprint.model_walk import listed_once, repository_root
from blueprint.parts_folder import FOLDER
from blueprint.profile import load_state
from blueprint.projects import fixture_roots
from blueprint.stacks.node import node_build_outputs
from blueprint.tools.languages import ENDINGS, INTERPRETERS, NODE, PYTHON, SHELL, UNKNOWN

if TYPE_CHECKING:
    from collections.abc import Callable

ROW = "gate.code-owned"
FIXTURE_FOLDERS = frozenset({"__snapshots__", "testdata"})
__all__ = ["NODE", "PYTHON", "ROW", "SHELL", "UNKNOWN", "CodeFile", "blueprint_owned", "code_files", "exceptions", "listed", "owned"]
_REGULAR = ("100644", "100755")
_HEAD = 256
_TIMEOUT = 120


@dataclass(frozen=True)
class CodeFile:
    path: str
    language: str


def _interpreter_language(first_line: str) -> str:
    words = first_line[2:].split()
    if words and PurePosixPath(words[0]).name == "env":
        words = [w for w in words[1:] if not w.startswith("-") and "=" not in w]
    if not words:
        return UNKNOWN
    return INTERPRETERS.get(PurePosixPath(words[0]).name.rstrip("0123456789."), UNKNOWN)


def _language(repo: Path, rel: str) -> str | None:
    ending = PurePosixPath(rel).suffix
    if ending in ENDINGS:
        return ENDINGS[ending]
    if ending and not (repo / rel).stat().st_mode & 0o111:
        return None
    with (repo / rel).open("rb") as handle:
        head = handle.read(_HEAD)
    if not head.startswith(b"#!"):
        return None
    # lossy-ok: detect
    return _interpreter_language(head.split(b"\n", 1)[0].decode("utf-8", errors="replace"))


def _git_listing(repo: Path) -> listing.FileListing | None:
    try:
        done = subprocess.run(
            ["git", *listing.LS_FILES], cwd=repo, capture_output=True, text=True, errors="surrogateescape", check=False, timeout=_TIMEOUT
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return listing.parse(done.stdout) if done.returncode == 0 else None


def tracked(repo: Path) -> list[str]:
    found = listed_once(repo, lambda: _git_listing(repo))
    return [] if found is None else sorted(found.tracked)


def _git_paths(repo: Path, found: listing.FileListing | None) -> list[str] | None:
    if (found := found or listed_once(repo, lambda: _git_listing(repo))) is None:
        return None
    paths = [p for p in found.tracked if found.modes[p] in _REGULAR]
    return sorted({*paths, *found.untracked})


def is_fixture(rel: str, roots: tuple[str, ...] = (".",)) -> bool:
    return sample_data.position(rel, roots) is not None or not FIXTURE_FOLDERS.isdisjoint(PurePosixPath(rel).parts)


def laid_out(files: list[str], repo: Path | None = None) -> list[str]:
    if repo is None:
        return [rel for rel in files if not is_fixture(rel)]
    return [rel for rel in authored(files, repo) if FIXTURE_FOLDERS.isdisjoint(PurePosixPath(rel).parts)]


def authored(files: list[str], folder: Path) -> list[str]:
    repo = repository_root(folder)
    prefix = folder.resolve().relative_to(repo).as_posix()
    roots = (".", *fixture_roots(repo))
    return [rel for rel in files if sample_data.position(posixpath.normpath(f"{prefix}/{rel}"), roots) is None]


def sample_folders(files: list[str], folder: Path) -> list[str]:
    repo = repository_root(folder)
    prefix = folder.resolve().relative_to(repo).as_posix()
    roots = (".", *fixture_roots(repo))
    return sorted(
        {
            posixpath.relpath(found, prefix)
            for rel in files
            if (found := sample_data.position(posixpath.normpath(f"{prefix}/{rel}"), roots)) is not None
        }
    )


def built(repo: Path) -> tuple[str, ...]:
    return node_build_outputs.proved(repo)


def code_files(repo: Path, known: listing.FileListing | None = None) -> list[CodeFile] | None:
    paths = _git_paths(repo, known)
    if paths is None:
        return None
    out = []
    outputs = tuple(f"{folder}/" for folder in built(repo))
    for rel in (p for p in paths if not p.startswith(outputs)):
        path = repo / rel
        if path.is_symlink() or not path.is_file():
            continue
        if (language := _language(repo, rel)) is not None:
            out.append(CodeFile(rel, language))
    return out


def blueprint_owned(rel: str) -> bool:
    return rel.startswith(f"{FOLDER}/")


def exceptions(repo: Path, today: date | None = None) -> Callable[[str], bool]:
    day = today or datetime.now(UTC).astimezone().date()
    yes = [
        o for o in load_state(repo, day).overrides if o.id == ROW and o.scope and o.problem(day) is None and o.record.lacks_yes(day) is None
    ]
    return lambda rel: any(o.covers(rel, None, None) for o in yes)


def listed(repo: Path, language: str, known: listing.FileListing | None = None) -> list[str] | None:
    return listed_from(repo, language, code_files(repo, known))


def listed_from(repo: Path, language: str, found: list[CodeFile] | None) -> list[str] | None:
    if found is None:
        return None
    excepted = exceptions(repo)
    return [f.path for f in found if f.language == language and not excepted(f.path)]


def owned(file: CodeFile, modules: tuple[tuple[str, str], ...]) -> bool:
    if blueprint_owned(file.path):
        return file.language == SHELL
    if file.language == UNKNOWN:
        return False
    return any((path == "." or file.path.startswith(f"{path}/")) and file.language in {stack, SHELL} for path, stack in modules)
