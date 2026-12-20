"""ruff: what it keeps out of lint and format (its exclude lists, `per-file-ignores` of `ALL`, a bare `# ruff: noqa` header)."""

from __future__ import annotations

import posixpath
import shlex
from dataclasses import dataclass
from typing import TYPE_CHECKING

from blueprint.config_at import as_table, grep, join, norm, read_toml, strings
from blueprint.tools.base import At, Hider, Tool

if TYPE_CHECKING:
    from collections.abc import Callable

# ruff reads the first of these that is a config, and that one whole, never a merge (probed with `ruff check --show-settings`).
DOT = ".ruff.toml"
PLAIN = "ruff.toml"
FILES = (DOT, PLAIN, "pyproject.toml")
# The two that are ruff's own files: pyproject.toml also holds other tools' settings.
CONFIG_FILES = FILES[:2]
CHECK = "ruff check"
# isort rules only, with the repo's own settings; no cache folder left behind; exit 0 once fixed
SORT_IMPORTS = "ruff check --no-cache --select I --fix-only"
FIX = "ruff check --fix"  # ruff applies only the fixes it calls safe unless `--unsafe-fixes` is added
SETUP = "uv sync --locked"


def uv_run(project: str, command: str, *args: str) -> list[str]:
    """`uv run --offline --project <project> <command> <args>`: the repo's own ruff, run from the folder that holds `project`.

    The engine passes the project's absolute path (its own working directory may be another checkout's); the commands it prints pass
    `.` after a `cd <folder> &&`, so the same words work from the repo root.
    """
    return ["uv", "run", "--offline", "--project", project, *command.split(), *args]


def in_folder(folder: str, command: str) -> str:
    """`command` as the owner types it from the repo root: after a `cd` when the project is a folder below the root."""
    return command if folder == "." else f"cd {shlex.quote(folder)} && {command}"


@dataclass(frozen=True)
class Resolved:
    """The file ruff reads for a folder and the ruff settings in it."""

    source: str
    settings: dict[str, object]


def resolve(load: Callable[[str], dict[str, object] | None]) -> Resolved | None:
    """The config ruff uses in a folder. `load(name)` gives a file's parsed TOML, or None when the folder has no such file.

    A pyproject counts only with a `[tool.ruff]` table; the two ruff files count even when empty.
    """
    for name in FILES:
        data = load(name)
        if data is None:
            continue
        if name != "pyproject.toml":
            return Resolved(name, data)
        tool = as_table(data.get("tool"))
        if "ruff" in tool:
            return Resolved(name, as_table(tool["ruff"]))
    return None


@dataclass(frozen=True)
class Config:
    """One config in an `extend` chain: the repo-relative folder its patterns are read from, and its ruff settings."""

    folder: str
    settings: dict[str, object]


# What each exclusion setting does in a chain (probed with `ruff check --show-settings`, 2026-12-17): a plain list or map is replaced
# by the child's, or inherited when the child sets none; an `extend-*` one keeps the parent's and the child's.
_EXCLUDES = (
    ("ruff exclude", ("exclude",), False),
    ("ruff exclude", ("extend-exclude",), True),
    ("ruff lint exclude", ("lint", "exclude"), False),
    ("ruff format exclude", ("format", "exclude"), False),
)
_IGNORES = ((("per-file-ignores",), False), (("lint", "per-file-ignores"), False), (("lint", "extend-per-file-ignores"), True))
_MAX_EXTEND = 8  # a longer chain is a loop or a mistake; ruff would refuse it too


def _ruff_folder_of(path: str) -> str:
    return posixpath.dirname(path) or "."


def _ruff_table(path: str, data: dict[str, object]) -> dict[str, object]:
    """The ruff settings in a parsed file: the whole of a ruff file, the `[tool.ruff]` table of a pyproject."""
    return as_table(as_table(data.get("tool")).get("ruff")) if posixpath.basename(path) == "pyproject.toml" else data


def chain(folder: str, load: Callable[[str], dict[str, object] | None]) -> list[Config]:
    """The configs ruff merges for `folder`, parent-most first: the file it reads, then each file that one `extend`s.

    `load(path)` gives the parsed TOML of a repo-relative path, or None when there is no such file. An `extend` that is absolute,
    leaves the repo, points at nothing, or loops back ends the chain there.
    """
    first = resolve(lambda name: load(join(name, folder)))
    if first is None:
        return []
    queue, seen, out = [(join(first.source, folder), first.settings)], set[str](), list[Config]()
    for path, settings in queue:
        if path in seen or len(out) >= _MAX_EXTEND:
            continue
        seen.add(path)
        out.append(Config(_ruff_folder_of(path), settings))
        extend = settings.get("extend")
        target = posixpath.normpath(posixpath.join(_ruff_folder_of(path), extend)) if isinstance(extend, str) else ""
        if target and not target.startswith(("/", "~", "..")) and (data := load(target)) is not None:
            queue.append((target, _ruff_table(target, data)))
    return out[::-1]


def _ruff_setting(settings: dict[str, object], path: tuple[str, ...]) -> object | None:
    value: object = settings
    for key in path:
        if not isinstance(value, dict) or key not in value:
            return None
        value = value[key]
    return value


def _ruff_winners(configs: list[Config], path: tuple[str, ...], *, keep_all: bool) -> list[tuple[Config, object]]:
    """The configs whose value for `path` counts: all that set it for an `extend-*` option, else the child-most one."""
    hits = [(c, v) for c in configs if (v := _ruff_setting(c.settings, path)) is not None]
    return hits if keep_all else hits[-1:]


def _ruff_hiders(configs: list[Config]) -> list[Hider]:
    out = list[Hider]()
    for kind, path, keep_all in _EXCLUDES:
        out += [Hider(kind, join(norm(g), c.folder)) for c, v in _ruff_winners(configs, path, keep_all=keep_all) for g in strings(v)]
    for path, keep_all in _IGNORES:
        for c, v in _ruff_winners(configs, path, keep_all=keep_all):
            out += [
                Hider("ruff per-file-ignores ALL", join(norm(g), c.folder)) for g, rules in as_table(v).items() if "ALL" in strings(rules)
            ]
    return out


def _hidden_ruff(at: At) -> list[Hider]:
    """What the config ruff reads excludes, in this folder and in every other folder with a config that mentions an exclusion.

    The pyproject's `[tool]` table comes in with `at`, so that file is not opened twice.
    """
    own = join("pyproject.toml", at.folder)

    def load(path: str) -> dict[str, object] | None:
        if path == own:
            return {"tool": at.tool}
        return read_toml(at.repo / path) if (at.repo / path).is_file() else None

    nested = {_ruff_folder_of(p) for p in grep(at.repo, r"exclude|per-file-ignores", ".", ("ruff.toml", "pyproject.toml"))}
    return [h for folder in [at.folder, *sorted(nested - {at.folder})] for h in _ruff_hiders(chain(folder, load))]


TOOL = Tool(id="ruff", language="python", header=r"ruff:[[:space:]]*noqa[[:space:]]*$", hidden=_hidden_ruff)
