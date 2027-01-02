from __future__ import annotations

import posixpath
from functools import partial
from pathlib import Path
from typing import TYPE_CHECKING

from blueprint import code_files, config, parts_folder
from blueprint.floor.judge import Judge, fixtures, paths, toml_file, under
from blueprint.model import toml_table
from blueprint.model_walk import walk_cache
from blueprint.stacks.node.floor import javascript
from blueprint.tools import floor_pyrefly, floor_ruff, floor_shellcheck, ruff

if TYPE_CHECKING:
    from collections.abc import Iterable
    from datetime import date

RUFF_BASE = floor_ruff.BASE
PYREFLY_BASE = floor_pyrefly.BASE
_HERE = Path(__file__).resolve().parent
_SHOWN = 8

Settings = dict[str, object]


def bases() -> dict[str, str]:
    python = {name: (_HERE / name).read_text(encoding="utf-8") for name in (RUFF_BASE, PYREFLY_BASE)}
    return {**python, **javascript.bases()}


def _placed(found: dict[str, str]) -> dict[str, str]:
    return {f"{parts_folder.FOLDER}/{name}": text for name, text in found.items()}


def rendered() -> dict[str, str]:
    return _placed(bases())


def rendered_for(stacks: Iterable[str], *, javascript_code: bool) -> dict[str, str]:
    python = {RUFF_BASE, PYREFLY_BASE} if floor_ruff.STACK in stacks else set[str]()
    scripted = set(javascript.bases()) if javascript_code else set[str]()
    return _placed({name: text for name, text in bases().items() if name in python | scripted})


def _read_named(repo: Path, folder: str, names: set[str], name: str) -> Settings | None:
    return toml_file(repo, posixpath.join(folder, name)) if name in names else None


def _ruff_configs(repo: Path, paths: list[str]) -> list[str]:
    folders: dict[str, set[str]] = {}
    for path in paths:
        name = posixpath.basename(path)
        if name in ruff.FILES and not path.startswith(f"{parts_folder.FOLDER}/"):
            folders.setdefault(posixpath.dirname(path), set()).add(name)
    out = []
    for folder, names in sorted(folders.items()):
        found = ruff.resolve(partial(_read_named, repo, folder, names))
        if found is not None:
            out.append(posixpath.join(folder, found.source))
    return out


def reaches(repo: Path, path: str, today: date) -> bool:
    if posixpath.basename(path) in {*ruff.FILES, floor_pyrefly.MANIFEST}:
        return _ruff_chain(Judge(repo, today), path)
    return javascript.reaches(repo, path, today)


def _ruff_chain(judge: Judge, path: str) -> bool:
    if path == f"{parts_folder.FOLDER}/{RUFF_BASE}":
        return True
    if path in judge.chains:
        return judge.chains[path]
    judge.chains[path] = False
    data = toml_file(judge.repo, path)
    table = None if data is None else toml_table(data, "tool", floor_ruff.NAME) if path.endswith(floor_pyrefly.MANIFEST) else data
    extend = None if table is None else table.get("extend")
    if table is None or not isinstance(extend, str):
        if table is not None and "extend" not in table:
            judge.unreached.append((floor_ruff.NAME, path))
        judge.found.append(
            f'{path}: {floor_ruff.NAME} does not reach the floor: `extend = ".config/blueprint/{RUFF_BASE}"` from the repo root'
        )
        return False
    judge.settings(path, floor_ruff.NAME, table, floor_ruff.weakens)
    judge.chains[path] = _ruff_chain(judge, posixpath.normpath(posixpath.join(posixpath.dirname(path), extend)))
    return judge.chains[path]


def _uncovered(files: list[str], configs: list[str]) -> list[str]:
    folders = {posixpath.dirname(c) for c in configs}
    if "" in folders:
        return []
    return [f for f in files if not any(f.startswith(f"{folder}/") for folder in folders)]


def _pyrefly_configs(judge: Judge, paths: list[str], stack_manifest: str) -> None:
    base = f"{parts_folder.FOLDER}/{PYREFLY_BASE}"
    mine = [p for p in paths if posixpath.basename(p) in {floor_pyrefly.OWN_FILE, floor_pyrefly.MANIFEST}]
    for path in sorted({*mine, stack_manifest}):
        data = toml_file(judge.repo, path)
        if data is None:
            continue
        table = data if path.endswith(floor_pyrefly.OWN_FILE) else toml_table(data, "tool", floor_pyrefly.NAME)
        if not table and path != stack_manifest:
            continue
        extends = table.get("extends")
        target = posixpath.normpath(posixpath.join(posixpath.dirname(path), extends)) if isinstance(extends, str) else ""
        if target != base:
            if "extends" not in table:
                judge.unreached.append((floor_pyrefly.NAME, path))
            judge.found.append(
                f"{path}: {floor_pyrefly.NAME} does not reach the floor: "
                f'[tool.{floor_pyrefly.NAME}] `extends = ".config/blueprint/{PYREFLY_BASE}"`'
            )
            continue
        judge.settings(path, floor_pyrefly.NAME, table, floor_pyrefly.weakens)


@walk_cache()
def judged(repo: Path, today: date) -> Judge:
    judge = Judge(repo, today)
    _judge_python(judge)
    javascript.judge_into(judge)
    for path in paths(repo):
        if posixpath.basename(path) in floor_shellcheck.CONFIGS:
            for key, why in floor_shellcheck.weaknesses((repo / path).read_text(encoding="utf-8")):
                judge.refuse(path, f"{floor_shellcheck.NAME}.{key}", why)
    return judge


def problems(repo: Path, today: date) -> list[str]:
    return judged(repo, today).found


def _judge_python(judge: Judge) -> None:
    repo = judge.repo
    files = code_files.listed(repo, code_files.PYTHON)
    if files is None:
        message = "git cannot list the files of this repository"
        raise ValueError(message)
    if not files:
        return
    skipped = fixtures(repo)
    files = [f for f in files if not under(f, skipped)]
    listed = [p for p in paths(repo) if not under(p, skipped)]
    configs = _ruff_configs(repo, listed)
    for path in configs:
        _ruff_chain(judge, path)
    manifest = config.manifest(repo).relative_to(repo).as_posix()
    if loose := _uncovered(files, configs):
        if (repo / manifest).is_file() and any(under(f, (posixpath.dirname(manifest),)) or "/" not in manifest for f in loose):
            judge.unreached.append((floor_ruff.NAME, manifest))
        more = f" and {len(loose) - _SHOWN} more" if len(loose) > _SHOWN else ""
        judge.found.append(
            f"no {floor_ruff.NAME} config above {', '.join(loose[:_SHOWN])}{more}, so "
            f"{floor_ruff.NAME} reads them under its defaults: add a root {ruff.PLAIN} that "
            f"extends the floor"
        )
    _pyrefly_configs(judge, listed, manifest)
    for path in (p for p in listed if posixpath.basename(p) == floor_pyrefly.MANIFEST):
        if "shelf-preset" in toml_table(toml_file(repo, path) or {}, "tool"):
            judge.found.append(f"{path}: delete [tool.shelf-preset]: the rule floor replaced it, and adding a rule needs no declaration")
