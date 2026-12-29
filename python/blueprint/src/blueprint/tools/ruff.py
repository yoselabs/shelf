from __future__ import annotations

import posixpath
import shlex
from dataclasses import dataclass
from typing import TYPE_CHECKING

from blueprint.config_at import as_table, grep, join, norm, read_toml, strings
from blueprint.tools.base import At, Hider, Tool

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

DOT = ".ruff.toml"
PLAIN = "ruff.toml"
FILES = (DOT, PLAIN, "pyproject.toml")
CONFIG_FILES = FILES[:2]
CHECK = "ruff check"
SORT_IMPORTS = "ruff check --no-cache --select I --fix-only"
FIX = "ruff check --fix"
SETUP = "uv sync --locked"


def uv_run(project: str, command: str, *args: str) -> list[str]:
    return ["uv", "run", "--offline", "--project", project, *command.split(), *args]


def in_folder(folder: str, command: str) -> str:
    return command if folder == "." else f"cd {shlex.quote(folder)} && {command}"


@dataclass(frozen=True)
class Resolved:
    source: str
    settings: dict[str, object]


def resolve(load: Callable[[str], dict[str, object] | None]) -> Resolved | None:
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


def groups(repo: Path, folder: Path, targets: list[str]) -> list[list[str]]:
    repo = repo.resolve()
    nearest: dict[Path, Path | None] = {}
    grouped: dict[Path | None, list[str]] = {}
    for target in targets:
        parent = (folder / target).resolve().parent
        trail = []
        while parent not in nearest:
            found = resolve(lambda name, parent=parent: read_toml(parent / name) if (parent / name).is_file() else None)
            if found is not None:
                nearest[parent] = parent / found.source
                break
            trail.append(parent)
            if parent == repo or not parent.is_relative_to(repo):
                nearest[parent] = None
                break
            parent = parent.parent
        owner = nearest[parent]
        for visited in trail:
            nearest[visited] = owner
        grouped.setdefault(owner, []).append(target)
    return list(grouped.values())


@dataclass(frozen=True)
class Config:
    folder: str
    settings: dict[str, object]


_EXCLUDES = (
    ("ruff exclude", ("exclude",), False),
    ("ruff exclude", ("extend-exclude",), True),
    ("ruff lint exclude", ("lint", "exclude"), False),
    ("ruff format exclude", ("format", "exclude"), False),
)
_IGNORES = ((("per-file-ignores",), False), (("lint", "per-file-ignores"), False), (("lint", "extend-per-file-ignores"), True))
_MAX_EXTEND = 8


def _ruff_folder_of(path: str) -> str:
    return posixpath.dirname(path) or "."


def _ruff_table(path: str, data: dict[str, object]) -> dict[str, object]:
    return as_table(as_table(data.get("tool")).get("ruff")) if posixpath.basename(path) == "pyproject.toml" else data


def chain(folder: str, load: Callable[[str], dict[str, object] | None]) -> list[Config]:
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
    own = join("pyproject.toml", at.folder)

    def load(path: str) -> dict[str, object] | None:
        if path == own:
            return {"tool": at.tool}
        return read_toml(at.repo / path) if (at.repo / path).is_file() else None

    nested = {_ruff_folder_of(p) for p in grep(at.repo, r"exclude|per-file-ignores", ".", ("ruff.toml", "pyproject.toml"))}
    return [h for folder in [at.folder, *sorted(nested - {at.folder})] for h in _ruff_hiders(chain(folder, load))]


TOOL = Tool(id="ruff", language="python", header=r"ruff:[[:space:]]*noqa[[:space:]]*$", hidden=_hidden_ruff)
