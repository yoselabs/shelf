"""What every tool's exclusion reader shares: the `Hider` record, config readers, git listing and glob reach.

Each tool owns its own reader (`hidden_ruff`, `hidden_pyrefly`, `hidden_biome`, `hidden_tsconfig`); this is only what two of them need.
"""

from __future__ import annotations

import json
import posixpath
import re
import subprocess
import tomllib
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path, PurePosixPath
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Iterable

GIT_TIMEOUT = 60.0
# a string, a line comment, or a block comment (to the end when it never closes): the string is kept, the comments dropped
_JSONC_TOKEN = re.compile(r'"(?:\\.|[^"\\])*"|//[^\n]*|/\*(?:.*?\*/|.*)', re.DOTALL)


@dataclass(frozen=True)
class Hider:
    """One thing that keeps files out of a gate: what kind it is and the subject an allow key matches."""

    kind: str
    subject: str


def git_lines(repo: Path, *args: str) -> list[str]:
    done = subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True, check=False, timeout=GIT_TIMEOUT)
    return [p for p in done.stdout.split("\0") if p]


def files_under(repo: Path, folder: str, suffixes: tuple[str, ...]) -> list[str]:
    """Repo-relative paths of the files git tracks or would track, below `folder`, with one of `suffixes`."""
    listed = git_lines(repo, "ls-files", "-z", "--cached", "--others", "--exclude-standard", "--", *([] if folder == "." else [folder]))
    return sorted({p for p in listed if p.endswith(suffixes) and (repo / p).is_file()})


def grep(repo: Path, pattern: str, folder: str, suffixes: tuple[str, ...]) -> list[str]:
    """Repo-relative paths whose text holds a line matching `pattern`: one `git grep`, so no tracked file is opened here."""
    scope = [f"{'' if folder == '.' else f'{folder}/'}*{s}" for s in suffixes]
    return sorted(git_lines(repo, "grep", "-z", "-l", "--untracked", "-E", pattern, "--", *scope))


def join(path: str, folder: str) -> str:
    """`path` as the repo sees it: a tool run in `folder` reads `../frontend` as `frontend`, so the joined path is normalised."""
    return path if folder == "." else posixpath.normpath(f"{folder}/{path}")


def norm(pattern: str) -> str:
    return pattern.removeprefix("./").rstrip("/")


@lru_cache(maxsize=512)
def _regex(pattern: str) -> re.Pattern[str]:
    """A glob as editors read it: `*` stays inside a folder, `**/` is any depth, `?` one character, `[...]` a class."""
    out, i = "", 0
    while i < len(pattern):
        if pattern.startswith("**/", i):
            out, i = out + "(?:.*/)?", i + 3
        elif pattern.startswith("**", i):
            out, i = out + ".*", i + 2
        elif pattern[i] == "*":
            out, i = out + "[^/]*", i + 1
        elif pattern[i] == "?":
            out, i = out + "[^/]", i + 1
        elif pattern[i] == "[" and (end := pattern.find("]", i + 2)) > 0:
            body = pattern[i + 1 : end]
            out, i = out + "[" + ("^" + body[1:] if body.startswith("!") else body) + "]", end + 1
        else:
            out, i = out + re.escape(pattern[i]), i + 1
    try:
        return re.compile(out)
    except re.error:  # a class like `[z-a]`: no editor reads it as a glob either, so it names only itself
        return re.compile(re.escape(pattern))


def reaches(pattern: str, path: str) -> bool:
    """Whether an include or exclude entry covers `path`: the path itself, a folder holding it, or a glob over either."""
    entry = norm(pattern)
    parts = PurePosixPath(path).parts
    ancestors = ["/".join(parts[: n + 1]) for n in range(len(parts))]
    return any(a == entry or _regex(entry).fullmatch(a) is not None for a in ancestors)


def gap(patterns: Iterable[str], files: Iterable[str], base: str) -> list[str]:
    """The files no pattern reaches, one subject per top folder (`tests/*`) or per file at the top (`conftest.py`), under `base`."""
    listed = [norm(p) for p in patterns if not p.startswith(("!", ".."))]
    left = sorted({f for f in files if not any(reaches(p, f) for p in listed)})
    return [join(sub, base) for sub in sorted({f"{f.split('/', 1)[0]}/*" if "/" in f else f for f in left})]


def strings(value: object) -> list[str]:
    return [v for v in value if isinstance(v, str)] if isinstance(value, list) else []


def as_table(value: object) -> dict[str, object]:
    return value if isinstance(value, dict) else {}


def read_toml(path: Path) -> dict[str, object]:
    if not path.is_file():
        return {}
    try:
        return tomllib.loads(path.read_text(encoding="utf-8"))
    except (tomllib.TOMLDecodeError, OSError) as exc:
        msg = f"{path.name} does not parse ({exc}), so what it hides cannot be listed"
        raise ValueError(msg) from exc


def read_jsonc(path: Path) -> dict[str, object]:
    """A JSON file with comments and trailing commas (Biome and tsconfig both allow them); {} when there is no file."""
    if not path.is_file():
        return {}
    text = _JSONC_TOKEN.sub(lambda m: m.group() if m.group().startswith('"') else "", path.read_text(encoding="utf-8"))
    try:
        loaded = json.loads(re.sub(r",(\s*[}\]])", r"\1", text))
    except json.JSONDecodeError as exc:
        msg = f"{path.name} does not parse ({exc}), so what it hides cannot be listed"
        raise ValueError(msg) from exc
    return as_table(loaded)
