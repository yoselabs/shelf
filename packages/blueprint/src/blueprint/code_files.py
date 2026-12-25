"""Every code file of a repo, its language and the `[[module]]` that owns it (shelf-qoh5.2).

The `gate.code-owned` row and the linters read this one list, so a file one of them sees is a file the others see. Code is a file
git tracks or would add, with a code ending, or with no ending and a shebang line. No folder or file name is skipped here: the only
way out of the list is the owner's dated `[[override]] id = "gate.code-owned"`.
"""

from __future__ import annotations

import subprocess
from dataclasses import dataclass
from datetime import date
from pathlib import Path, PurePosixPath

from blueprint import listing
from blueprint.parts_folder import FOLDER
from blueprint.profile import load_state

ROW = "gate.code-owned"
PYTHON, SHELL, NODE, UNKNOWN = "python", "shell", "node", ""
_ENDINGS = {
    **dict.fromkeys((".py", ".pyi"), PYTHON),
    **dict.fromkeys((".sh", ".bash", ".bats"), SHELL),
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
    if ending:
        return _ENDINGS.get(ending)
    with (repo / rel).open("rb") as handle:
        head = handle.read(_HEAD)
    if not head.startswith(b"#!"):
        return None
    return _interpreter_language(head.split(b"\n", 1)[0].decode("utf-8", errors="replace"))


def _git_paths(repo: Path) -> list[str] | None:
    """The regular files of `repo` git tracks or would add, relative to `repo`; None when git cannot tell."""
    try:
        done = subprocess.run(["git", *listing.LS_FILES], cwd=repo, capture_output=True, check=False, timeout=_TIMEOUT)
    except (OSError, subprocess.SubprocessError):
        return None
    if done.returncode != 0:
        return None
    found = listing.parse(done.stdout.decode("utf-8", errors="surrogateescape"))
    paths = [p for p in found.tracked if found.modes[p] in _REGULAR]
    return sorted({*paths, *found.untracked})


def code_files(repo: Path) -> list[CodeFile] | None:
    """Every code file of `repo`; None when git cannot list them (the caller must then not narrow anything)."""
    paths = _git_paths(repo)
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


def excepted(repo: Path, rel: str, today: date | None = None) -> bool:
    """Whether the owner's dated, unexpired `[[override]]` of this row names `rel`."""
    day = today or date.today()  # noqa: DTZ011 -- override expiry is a calendar date in the owner's zone
    return any(
        o.id == ROW and o.scope and o.problem(day) is None and o.record.lacks_yes(day) is None and o.covers(rel, None, None)
        for o in load_state(repo, day).overrides
    )


def listed(repo: Path, language: str) -> list[str] | None:
    """The files a linter of `language` reads: all of them but the owner's exceptions; None when git cannot list them."""
    found = code_files(repo)
    if found is None:
        return None
    return [f.path for f in found if f.language == language and not excepted(repo, f.path)]


def owned(file: CodeFile, modules: tuple[tuple[str, str], ...]) -> bool:
    """Whether a `(path, stack)` module owns `file`: one of its language above it, any module for shell."""
    if blueprint_owned(file.path):
        return file.language == SHELL
    if file.language == UNKNOWN:
        return False
    return any((path == "." or file.path.startswith(f"{path}/")) and file.language in {stack, SHELL} for path, stack in modules)
