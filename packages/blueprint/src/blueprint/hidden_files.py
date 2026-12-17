"""The hidden-files audit: every ignore that keeps a file out of the lint and type gates, each needing a written reason.

A gate is only as wide as the files it reads. A `project-excludes` glob that is too wide, a `# pyrefly: ignore-errors` or `# ruff: noqa`
header, a folder `project-includes` never names, a Biome `!folder`, a tsconfig `exclude`: each makes a file the gate passes without looking
at it (shelf beads j4qq and 66d2: the type gate skipped 312 production files, unseen). A test cannot see that.

This replaced the `blind-spots` gate step, which found them by planting a defect in a temp copy of every tracked `*.py` and running
pyrefly and ruff over the copy: ~26 s a run, rerun on any `*.py` change, for a list that moves a few times a year. This one reads the
config and one `git grep` for the headers (well under a second), and runs only in the `/blueprint` audit (row `stack.hidden-files`,
audit-only), never in `just check`. Not a twin for node either: no canary, only the config and the headers.

What it lists (the subject is what the allow file's key is matched against):
- ruff `exclude`, `extend-exclude`, `lint.exclude`, `format.exclude`: the glob; `per-file-ignores` of `ALL` (one rule is routine): the glob
- a bare `# ruff: noqa` or a `# pyrefly: ignore-errors` header: the file
- pyrefly `project-excludes`: the glob; tracked `*.py` files no `project-includes` entry reaches: `<folder>/*`, or the file at the top
- Biome `files.includes` negations (`!path`), v1 `ignore` lists; tracked files no positive `includes` entry reaches
- tsconfig `exclude`; tracked `*.ts`/`*.tsx` no `include` entry reaches; `// @ts-nocheck` and `biome-ignore-all` headers

`.config/hidden-files/allow.toml` is the justification record, each key a path, a glob or an fnmatch pattern with its reason (and optionally
`until`):

    [allow]
    "packages/a/bench/run_*.py" = "optional engines, never installed in the shared venv"

An entry with no reason, one that ran out, or one matching nothing hidden fails too, so the list never outlives the need.
"""

from __future__ import annotations

import json
import posixpath
import re
import subprocess
import tomllib
from dataclasses import dataclass
from fnmatch import fnmatchcase
from functools import lru_cache
from pathlib import Path, PurePosixPath
from typing import TYPE_CHECKING

from blueprint.exemption import lapsed, reason_of
from blueprint.model import python_folder
from blueprint.profile import load_state
from blueprint.stdlib_shadow import tracked_python

if TYPE_CHECKING:
    from collections.abc import Iterable
    from datetime import date

ALLOW_FILE = ".config/hidden-files/allow.toml"  # the consumer's own record, relative to the repo
GIT_TIMEOUT = 60.0
_PY_HEADER = r"^[[:space:]]*#[[:space:]]*(ruff:[[:space:]]*noqa[[:space:]]*$|pyrefly:[[:space:]]*ignore-errors)"
_TS_HEADER = r"^[[:space:]]*(//|/\*)[[:space:]]*(@ts-nocheck|biome-ignore-all)"
_TS_FILES = (".ts", ".tsx")
_BIOME_FILES = (".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".json", ".jsonc")
_MORE = 8  # problems the row names before "and N more"


@dataclass(frozen=True)
class Hider:
    """One thing that keeps files out of a gate: what kind it is and the subject an allow key matches."""

    kind: str
    subject: str


def _git(repo: Path, *args: str) -> list[str]:
    done = subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True, check=False, timeout=GIT_TIMEOUT)
    return [p for p in done.stdout.split("\0") if p]


def _files_under(repo: Path, folder: str, suffixes: tuple[str, ...]) -> list[str]:
    """Repo-relative paths of the files git tracks or would track, below `folder`, with one of `suffixes`."""
    listed = _git(repo, "ls-files", "-z", "--cached", "--others", "--exclude-standard", "--", *([] if folder == "." else [folder]))
    return sorted({p for p in listed if p.endswith(suffixes) and (repo / p).is_file()})


def _grep(repo: Path, pattern: str, folder: str, suffixes: tuple[str, ...]) -> list[str]:
    """Repo-relative paths whose text holds a line matching `pattern`: one `git grep`, so no tracked file is opened here."""
    scope = [f"{'' if folder == '.' else f'{folder}/'}*{s}" for s in suffixes]
    return sorted(_git(repo, "grep", "-z", "-l", "--untracked", "-E", pattern, "--", *scope))


def _join(path: str, folder: str) -> str:
    """`path` as the repo sees it: a tool run in `folder` reads `../frontend` as `frontend`, so the joined path is normalised."""
    return path if folder == "." else posixpath.normpath(f"{folder}/{path}")


def _norm(pattern: str) -> str:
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
    entry = _norm(pattern)
    parts = PurePosixPath(path).parts
    ancestors = ["/".join(parts[: n + 1]) for n in range(len(parts))]
    return any(a == entry or _regex(entry).fullmatch(a) is not None for a in ancestors)


def _gap(patterns: Iterable[str], files: Iterable[str], base: str) -> list[str]:
    """The files no pattern reaches, one subject per top folder (`tests/*`) or per file at the top (`conftest.py`), under `base`."""
    listed = [_norm(p) for p in patterns if not p.startswith(("!", ".."))]
    left = sorted({f for f in files if not any(reaches(p, f) for p in listed)})
    return [_join(sub, base) for sub in sorted({f"{f.split('/', 1)[0]}/*" if "/" in f else f for f in left})]


def _strings(value: object) -> list[str]:
    return [v for v in value if isinstance(v, str)] if isinstance(value, list) else []


def _as_table(value: object) -> dict[str, object]:
    return value if isinstance(value, dict) else {}


def _read_toml(path: Path) -> dict[str, object]:
    if not path.is_file():
        return {}
    try:
        return tomllib.loads(path.read_text(encoding="utf-8"))
    except (tomllib.TOMLDecodeError, OSError) as exc:
        msg = f"{path.name} does not parse ({exc}), so what it hides cannot be listed"
        raise ValueError(msg) from exc


def _jsonc(path: Path) -> dict[str, object]:
    """A JSON file with comments and trailing commas (Biome and tsconfig both allow them); {} when it cannot be read."""
    if not path.is_file():
        return {}
    text, out, i, quoted = path.read_text(encoding="utf-8"), list[str](), 0, False
    while i < len(text):
        ch = text[i]
        if quoted:
            out.append(ch)
            if ch == "\\":
                out.append(text[i + 1 : i + 2])
                i += 1
            elif ch == '"':
                quoted = False
        elif ch == '"':
            out.append(ch)
            quoted = True
        elif text.startswith("//", i):
            i = text.find("\n", i) - 1 if text.find("\n", i) >= 0 else len(text)
        elif text.startswith("/*", i):
            i = (text.find("*/", i + 2) + 1) if text.find("*/", i + 2) >= 0 else len(text)
        else:
            out.append(ch)
        i += 1
    try:
        loaded = json.loads(re.sub(r",(\s*[}\]])", r"\1", "".join(out)))
    except json.JSONDecodeError as exc:
        msg = f"{path.name} does not parse ({exc}), so what it hides cannot be listed"
        raise ValueError(msg) from exc
    return _as_table(loaded)


def _python(repo: Path) -> list[Hider]:
    folder = python_folder(repo)
    if folder is None:
        return []
    root = repo / folder
    pyproject = _as_table(_as_table(_read_toml(root / "pyproject.toml").get("tool")))
    ruff = {**_as_table(_read_toml(root / "ruff.toml")), **_as_table(_read_toml(root / ".ruff.toml")), **_as_table(pyproject.get("ruff"))}
    pyrefly = {**_as_table(_read_toml(root / "pyrefly.toml")), **_as_table(pyproject.get("pyrefly"))}
    lint, fmt = _as_table(ruff.get("lint")), _as_table(ruff.get("format"))
    out = [Hider("ruff exclude", _join(_norm(g), folder)) for g in (*_strings(ruff.get("exclude")), *_strings(ruff.get("extend-exclude")))]
    out += [Hider("ruff lint exclude", _join(_norm(g), folder)) for g in _strings(lint.get("exclude"))]
    out += [Hider("ruff format exclude", _join(_norm(g), folder)) for g in _strings(fmt.get("exclude"))]
    for source in (ruff.get("per-file-ignores"), lint.get("per-file-ignores"), lint.get("extend-per-file-ignores")):
        every = [g for g, rules in _as_table(source).items() if "ALL" in _strings(rules)]
        out += [Hider("ruff per-file-ignores ALL", _join(_norm(g), folder)) for g in every]
    out += [Hider("pyrefly project-excludes", _join(_norm(g), folder)) for g in _strings(pyrefly.get("project-excludes"))]
    if includes := _strings(pyrefly.get("project-includes")):
        prefix = "" if folder == "." else f"{folder}/"
        files = [p.removeprefix(prefix) for p in tracked_python(repo) if p.startswith(prefix)]
        out += [Hider("pyrefly project-includes does not reach it", g) for g in _gap(includes, files, folder)]
    out += [Hider("file header ignores every error", p) for p in _grep(repo, _PY_HEADER, ".", (".py",))]
    return out


def _node(repo: Path, folder: str) -> list[Hider]:
    root = repo / folder
    prefix = "" if folder == "." else f"{folder}/"
    biome = _jsonc(root / "biome.json") or _jsonc(root / "biome.jsonc")
    files, out = _as_table(biome.get("files")), list[Hider]()
    includes = _strings(files.get("includes"))
    out += [Hider("biome includes negation", _join(_norm(g[1:]), folder)) for g in includes if g.startswith("!")]
    for section in (files, _as_table(biome.get("linter")), _as_table(biome.get("formatter"))):
        out += [Hider("biome ignore", _join(_norm(g), folder)) for g in _strings(section.get("ignore"))]
    if [g for g in includes if not g.startswith("!")]:
        listed = [p.removeprefix(prefix) for p in _files_under(repo, folder, _BIOME_FILES)]
        out += [Hider("biome includes does not reach it", g) for g in _gap(includes, listed, folder)]
    tsconfig = _jsonc(root / "tsconfig.json")
    out += [Hider("tsconfig exclude", _join(_norm(g), folder)) for g in _strings(tsconfig.get("exclude"))]
    if include := _strings(tsconfig.get("include")):
        listed = [p.removeprefix(prefix) for p in _files_under(repo, folder, _TS_FILES)]
        out += [Hider("tsconfig include does not reach it", g) for g in _gap(include, listed, folder)]
    out += [Hider("file header ignores every error", p) for p in _grep(repo, _TS_HEADER, folder, (".ts", ".tsx", ".js", ".mjs"))]
    return out


def found(repo: Path) -> list[Hider]:
    """Everything that hides a file from the repo's lint and type gates, in a stable order."""
    folders = sorted({m.path for m in load_state(repo).modules if m.stack == "node"})
    seen: set[tuple[str, str]] = set()
    out: list[Hider] = []
    for hider in [*_python(repo), *(h for folder in folders for h in _node(repo, folder))]:
        if (hider.kind, hider.subject) not in seen:
            seen.add((hider.kind, hider.subject))
            out.append(hider)
    return out


def allowed(key: str, subject: str) -> bool:
    return key == subject or fnmatchcase(subject, key)


def problems(repo: Path, today: date) -> list[str]:
    """The lines to print: hiders with no reason, entries with no reason, entries matching nothing hidden, and entries that ran out."""
    try:
        allow = _as_table(_read_toml(repo / ALLOW_FILE).get("allow"))
        hiders = found(repo)
    except ValueError as exc:
        return [f"{exc}; fix the file, the audit cannot judge what is hidden"]
    out = [
        f"{h.subject}: {h.kind}; write its reason in {ALLOW_FILE}, or remove the ignore"
        for h in hiders
        if not any(allowed(key, h.subject) for key in allow)
    ]
    for key, entry in sorted(allow.items()):
        reason = reason_of(entry)
        if not reason.strip():
            out.append(f"{ALLOW_FILE}: {key} has no reason; every entry needs a one-line reason")
        elif not any(allowed(key, h.subject) for h in hiders):
            out.append(f"{ALLOW_FILE}: {key} no longer hides anything; delete its entry ({reason})")
        elif (late := lapsed(entry, today)) is not None:
            out.append(f"{ALLOW_FILE}: {key} {late}; close the gap, or extend `until` with the reason it still stands")
    return out


def summary(lines: list[str]) -> str:
    """The first problems, then how many more."""
    shown = "; ".join(lines[:_MORE])
    return shown + (f"; and {len(lines) - _MORE} more" if len(lines) > _MORE else "")
