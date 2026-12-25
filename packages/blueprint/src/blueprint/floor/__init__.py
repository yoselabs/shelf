"""The rule floor: one rule set per language, which a repo extends and may only add to (shelf-qoh5.10, .11).

`blueprint gate render` writes the base files into `.config/blueprint/`; the repo's own config points at them (`extend` for ruff,
`extends` for pyrefly). `problems` reads every ruff and pyrefly config of the repo and refuses each setting that is not on the short
list of ones that cannot weaken the floor. A key nobody listed is refused, so a new tool option is no hole.

The exit is the owner's `[[approval]]`, one rule in one file: `ignore:<CODE>` for a `per-file-ignores` entry that names one file, and
`floor:<setting>` (the file is the config that holds it) for anything else.
"""

from __future__ import annotations

import posixpath
import subprocess
import tomllib
from pathlib import Path
from typing import TYPE_CHECKING

from blueprint import approvals, code_files, config, listing, parts_folder
from blueprint.model import as_list, toml_table
from blueprint.tools import ruff

if TYPE_CHECKING:
    from collections.abc import Iterator
    from datetime import date

RUFF_BASE = "ruff.base.toml"
PYREFLY_BASE = "pyrefly.base.toml"
_HERE = Path(__file__).resolve().parent
_PYREFLY_FILE = "pyrefly.toml"
_GLOB = ("*", "?", "[", "{", "!")
_TIMEOUT = 120
_SHOWN = 8

Settings = dict[str, object]
# (dotted setting, value) -> why it weakens the floor, or None
Allowed = "Callable[[str, object], str | None]"


def bases() -> dict[str, str]:
    """file name -> text of each base file, as shipped."""
    return {name: (_HERE / name).read_text(encoding="utf-8") for name in (RUFF_BASE, PYREFLY_BASE)}


def rendered() -> dict[str, str]:
    """The base files by the repo-relative path `gate render` writes them to."""
    return {f"{parts_folder.FOLDER}/{name}": text for name, text in bases().items()}


# ruff's own defaults for the limits a repo may only lower (the base sets two of them).
_LIMITS = {
    "lint.mccabe.max-complexity": 10,
    "lint.pylint.max-args": 5,
    "lint.pylint.max-positional-args": 5,
    "lint.pylint.max-returns": 6,
    "lint.pylint.max-branches": 12,
    "lint.pylint.max-statements": 50,
    "lint.pylint.max-nested-blocks": 5,
    "lint.pylint.max-locals": 15,
    "lint.pylint.max-public-methods": 20,
    "lint.pylint.max-bool-expr": 5,
}
_RUFF_FREE = frozenset({"extend", "cache-dir", "line-length", "output-format", "target-version", "src", "lint.extend-select"})
_RUFF_FREE_UNDER = ("format.", "lint.isort.")
_RUFF_REFUSED = frozenset({"format.exclude"})
_BANNED_API = "lint.flake8-tidy-imports.banned-api"
_PYREFLY_FREE = frozenset(
    {
        "extends",
        "search-path",
        "project-includes",
        "python-version",
        "python-platform",
        "python-interpreter-path",
        "python-interpreter",
        "site-package-path",
        "skip-interpreter-query",
        "fallback-python-interpreter-name",
    }
)


def _flat(table: Settings, prefix: str = "") -> Iterator[tuple[str, object]]:
    """Every leaf of `table` as `(dotted key, value)`; a per-file-ignores map and each banned API stay whole."""
    for key, value in table.items():
        dotted = f"{prefix}{key}"
        if isinstance(value, dict) and not dotted.endswith("per-file-ignores") and prefix != f"{_BANNED_API}.":
            yield from _flat(value, f"{dotted}.")
        else:
            yield dotted, value


def _ruff_weakens(key: str, value: object) -> str | None:
    if key in _RUFF_FREE or (key.startswith(_RUFF_FREE_UNDER) and key not in _RUFF_REFUSED):
        return None
    if key in _LIMITS:
        limit = _LIMITS[key]
        return None if isinstance(value, int) and value <= limit else f"is above the floor's {limit}"
    if key.startswith(f"{_BANNED_API}."):
        named = isinstance(value, dict) and str(value.get("msg", "")).strip()
        return None if named else "needs a `msg` naming what to use instead"
    return "can switch off or narrow a rule"


def _pyrefly_weakens(key: str, value: object) -> str | None:
    if key in _PYREFLY_FREE:
        return None
    if key.startswith("errors."):
        return None if value in ("error", True) else f"is {value!r}: a kind is an error or the floor's own off list"
    if key == "use-ignore-files" and value is False:
        return None
    return "can switch off or narrow a check"


def _paths(repo: Path) -> list[str]:
    """Every file git tracks or would add."""
    done = subprocess.run(
        ["git", *listing.LS_FILES], cwd=repo, capture_output=True, text=True, errors="surrogateescape", check=False, timeout=_TIMEOUT
    )
    if done.returncode != 0:
        message = f"git cannot list the files: {done.stderr.strip()}"
        raise ValueError(message)
    found = listing.parse(done.stdout)
    return sorted({*found.tracked, *found.untracked})


def _read(repo: Path, rel: str) -> Settings | None:
    path = repo / rel
    if not path.is_file():
        return None
    return tomllib.loads(path.read_text(encoding="utf-8"))


class _Judge:
    def __init__(self, repo: Path, today: date) -> None:
        self.repo = repo
        self.granted = approvals.granted(repo, today)
        self.found: list[str] = []
        self.seen: set[str] = set()

    def refuse(self, file: str, key: str, why: str) -> None:
        if (f"floor:{key}", file) not in self.granted:
            self.found.append(f'{file}: `{key}` {why}. Delete it, or the owner approves rule = "floor:{key}" for this file')

    def per_file_ignores(self, file: str, key: str, value: object) -> None:
        folder = posixpath.dirname(file)
        for pattern, codes in value.items() if isinstance(value, dict) else ():
            target = posixpath.normpath(posixpath.join(folder, pattern))
            for code in map(str, as_list(codes)):
                one_file = not any(mark in pattern for mark in _GLOB) and (self.repo / target).is_file()
                if not one_file or (f"ignore:{code}", target) not in self.granted:
                    self.found.append(
                        f'{file}: `{key}` switches {code} off for "{pattern}". Fix the finding; only the owner can allow it, one rule in '
                        f'one file: rule = "ignore:{code}", file = one path'
                    )

    def settings(self, file: str, tool: str, settings: Settings, weakens: Allowed) -> None:
        for key, value in _flat(settings):
            if key.endswith("per-file-ignores") and tool == "ruff":
                self.per_file_ignores(file, f"{tool}.{key}", value)
            elif why := weakens(key, value):
                self.refuse(file, f"{tool}.{key}", why)

    def ruff_chain(self, start: str) -> None:
        """Judge each config from `start` up to the base, which the chain must end at."""
        path = start
        while path != f"{parts_folder.FOLDER}/{RUFF_BASE}":
            if path in self.seen:
                return
            self.seen.add(path)
            data = _read(self.repo, path)
            table = None if data is None else toml_table(data, "tool", "ruff") if path.endswith("pyproject.toml") else data
            extend = None if table is None else table.get("extend")
            if table is None or not isinstance(extend, str):
                self.found.append(f'{path}: ruff does not reach the floor: `extend = ".config/blueprint/{RUFF_BASE}"` from the repo root')
                return
            self.settings(path, "ruff", table, _ruff_weakens)
            path = posixpath.normpath(posixpath.join(posixpath.dirname(path), extend))


def _ruff_configs(repo: Path, paths: list[str]) -> list[str]:
    """The file ruff reads in each folder that holds a ruff config."""
    folders: dict[str, set[str]] = {}
    for path in paths:
        name = posixpath.basename(path)
        if name in ruff.FILES and not path.startswith(f"{parts_folder.FOLDER}/"):
            folders.setdefault(posixpath.dirname(path), set()).add(name)
    out = []
    for folder, names in sorted(folders.items()):
        found = ruff.resolve(lambda name: _read(repo, posixpath.join(folder, name)) if name in names else None)  # noqa: B023 -- called at once
        if found is not None:
            out.append(posixpath.join(folder, found.source))
    return out


def _uncovered(files: list[str], configs: list[str]) -> list[str]:
    """The Python files no ruff config of the repo sits above: ruff reads them under its own defaults."""
    folders = {posixpath.dirname(c) for c in configs}
    if "" in folders:
        return []
    return [f for f in files if not any(f.startswith(f"{folder}/") for folder in folders)]


def _pyrefly_configs(judge: _Judge, paths: list[str], stack_manifest: str) -> None:
    base = f"{parts_folder.FOLDER}/{PYREFLY_BASE}"
    mine = [p for p in paths if posixpath.basename(p) in (_PYREFLY_FILE, "pyproject.toml")]
    for path in sorted({*mine, stack_manifest}):
        data = _read(judge.repo, path)
        if data is None:
            continue
        table = data if path.endswith(_PYREFLY_FILE) else toml_table(data, "tool", "pyrefly")
        if not table and path != stack_manifest:
            continue
        extends = table.get("extends")
        target = posixpath.normpath(posixpath.join(posixpath.dirname(path), extends)) if isinstance(extends, str) else ""
        if target != base:
            judge.found.append(f'{path}: pyrefly does not reach the floor: [tool.pyrefly] `extends = ".config/blueprint/{PYREFLY_BASE}"`')
            continue
        judge.settings(path, "pyrefly", table, _pyrefly_weakens)


def problems(repo: Path, today: date) -> list[str]:
    """One line per way a config of `repo` falls below the floor. Raises ValueError or OSError when it cannot read them."""
    files = code_files.listed(repo, code_files.PYTHON)
    if files is None:
        message = "git cannot list the files of this repository"
        raise ValueError(message)
    if not files:
        return []
    paths = _paths(repo)
    judge = _Judge(repo, today)
    configs = _ruff_configs(repo, paths)
    for path in configs:
        judge.ruff_chain(path)
    if loose := _uncovered(files, configs):
        more = f" and {len(loose) - _SHOWN} more" if len(loose) > _SHOWN else ""
        judge.found.append(
            f"no ruff config above {', '.join(loose[:_SHOWN])}{more}, so ruff reads them under its defaults: add a root ruff.toml that "
            f"extends the floor"
        )
    manifest = config.manifest(repo).relative_to(repo).as_posix()
    _pyrefly_configs(judge, paths, manifest)
    for path in (p for p in paths if posixpath.basename(p) == "pyproject.toml"):
        if "shelf-preset" in toml_table(_read(repo, path) or {}, "tool"):
            judge.found.append(f"{path}: delete [tool.shelf-preset]: the rule floor replaced it, and adding a rule needs no declaration")
    return judge.found
