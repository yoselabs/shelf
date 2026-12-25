"""Every code file of a repo, its language and the `[[module]]` that owns it (shelf-qoh5.2).

The `gate.code-owned` row and the linters read this one list, so a file one of them sees is a file the others see. Code is a file
git tracks or would add, with a code ending, or with a shebang line and either no ending or the executable bit.
No folder or file name is skipped here: the only
way out of the list is the owner's dated `[[override]] id = "gate.code-owned"`.
"""

from __future__ import annotations

import subprocess
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path, PurePosixPath
from typing import TYPE_CHECKING

from blueprint import listing
from blueprint.model_walk import listed_once
from blueprint.parts_folder import FOLDER
from blueprint.profile import load_state

if TYPE_CHECKING:
    from collections.abc import Callable

ROW = "gate.code-owned"
PYTHON, SHELL, NODE, UNKNOWN = "python", "shell", "node", ""
_ENDINGS = {
    **dict.fromkeys((".py", ".pyi", ".pyw"), PYTHON),
    **dict.fromkeys((".sh", ".bash", ".bats", ".zsh", ".ksh"), SHELL),
    **dict.fromkeys((".js", ".mjs", ".cjs", ".jsx", ".ts", ".tsx", ".mts", ".cts"), NODE),
}
_INTERPRETERS = {
    **dict.fromkeys(("python", "pypy", "uv"), PYTHON),
    **dict.fromkeys(("sh", "bash", "dash", "zsh", "ksh", "bats"), SHELL),
    **dict.fromkeys(("node", "deno", "bun", "tsx", "ts-node"), NODE),
}
_REGULAR = ("100644", "100755")
_HEAD = 256
_TIMEOUT = 120


@dataclass(frozen=True)
class CodeFile:
    """`path` repo-relative; `language` is `UNKNOWN` for a shebang no linter of blueprint reads."""

    path: str
    language: str


def _interpreter_language(first_line: str) -> str:
    """The language of the program a shebang line starts (`env` and its flags and settings skipped, the version dropped)."""
    words = first_line[2:].split()
    if words and PurePosixPath(words[0]).name == "env":
        words = [w for w in words[1:] if not w.startswith("-") and "=" not in w]
    if not words:
        return UNKNOWN
    return _INTERPRETERS.get(PurePosixPath(words[0]).name.rstrip("0123456789."), UNKNOWN)


def _language(repo: Path, rel: str) -> str | None:
    """The language of `rel`, or None when it is no code."""
    ending = PurePosixPath(rel).suffix
    if ending in _ENDINGS:
        return _ENDINGS[ending]
    # Another ending is code only when the file can be run by its shebang: no ending, or the executable bit (a stat, not an open).
    if ending and not (repo / rel).stat().st_mode & 0o111:
        return None
    with (repo / rel).open("rb") as handle:
        head = handle.read(_HEAD)
    if not head.startswith(b"#!"):
        return None
    return _interpreter_language(head.split(b"\n", 1)[0].decode("utf-8", errors="replace"))


def _git_listing(repo: Path) -> listing.FileListing | None:
    try:
        done = subprocess.run(
            ["git", *listing.LS_FILES], cwd=repo, capture_output=True, text=True, errors="surrogateescape", check=False, timeout=_TIMEOUT
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return listing.parse(done.stdout) if done.returncode == 0 else None


def _git_paths(repo: Path, found: listing.FileListing | None) -> list[str] | None:
    """The regular files of `repo` git tracks or would add, relative to `repo`; None when git cannot tell."""
    if (found := found or listed_once(repo, lambda: _git_listing(repo))) is None:
        return None
    paths = [p for p in found.tracked if found.modes[p] in _REGULAR]
    return sorted({*paths, *found.untracked})


def code_files(repo: Path, known: listing.FileListing | None = None) -> list[CodeFile] | None:
    """Every code file of `repo`; None when git cannot list them (the caller must then not narrow anything).

    `known` is a listing the caller already holds (an audit asks git once).
    """
    paths = _git_paths(repo, known)
    if paths is None:
        return None
    out = []
    for rel in paths:
        path = repo / rel
        # A link is read where it points; a deleted tracked file and a folder (an untracked nested repo) hold no code here.
        if path.is_symlink() or not path.is_file():
            continue
        if (language := _language(repo, rel)) is not None:
            out.append(CodeFile(rel, language))
    return out


def blueprint_owned(rel: str) -> bool:
    """The engine's own rendered folder, at the repo root: blueprint is its module."""
    return rel.startswith(f"{FOLDER}/")


def exceptions(repo: Path, today: date | None = None) -> Callable[[str], bool]:
    """Whether the owner's dated, unexpired `[[override]]` of this row names a file; the state file is read once."""
    day = today or datetime.now(UTC).astimezone().date()  # override expiry is a calendar date in the owner's zone
    yes = [
        o for o in load_state(repo, day).overrides if o.id == ROW and o.scope and o.problem(day) is None and o.record.lacks_yes(day) is None
    ]
    return lambda rel: any(o.covers(rel, None, None) for o in yes)


def listed(repo: Path, language: str, known: listing.FileListing | None = None) -> list[str] | None:
    """The files a linter of `language` reads: all of them but the owner's exceptions; None when git cannot list them."""
    found = code_files(repo, known)
    if found is None:
        return None
    excepted = exceptions(repo)
    return [f.path for f in found if f.language == language and not excepted(f.path)]


def owned(file: CodeFile, modules: tuple[tuple[str, str], ...]) -> bool:
    """Whether a `(path, stack)` module owns `file`: one of its language above it, any module for shell."""
    if blueprint_owned(file.path):
        return file.language == SHELL
    if file.language == UNKNOWN:
        return False
    return any((path == "." or file.path.startswith(f"{path}/")) and file.language in {stack, SHELL} for path, stack in modules)
