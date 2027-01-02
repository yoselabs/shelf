from __future__ import annotations

import re
import tomllib
from collections import Counter
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import TYPE_CHECKING
from urllib.parse import unquote

from blueprint import config_at, escape_scan, setting_scan
from blueprint.floor.judge import paths
from blueprint.tools import importlinter, setting_ignores

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping
    from pathlib import Path

    from blueprint.escape_scan import Key


def _subject(rule: str) -> tuple[str, str] | None:
    key, value = setting_ignores.parted(rule)
    if key == "gitleaks.paths":
        return key, unquote(value)
    if (pattern := setting_ignores.excluded_path(rule)) is not None:
        return key, pattern
    if key == setting_ignores.RUFF_PER_FILE:
        pattern, _, code = unquote(value).rpartition(":")
        return f"{key}:{code}", pattern
    return None


def _matched_settings(keys: Iterable[Key], files: Iterable[str]) -> dict[Key, tuple[str, frozenset[str]]]:
    files = tuple(files)
    return {
        key: (
            subject[0],
            frozenset(name for name in files if re.search(subject[1], name))
            if subject[0] == "gitleaks.paths"
            else setting_scan.matching(key[1], subject[1], files),
        )
        for key in keys
        if (subject := _subject(key[0])) is not None
    }


def _rewritten_in_a_moved_folder(moved: Mapping[str, str], before: Iterable[str], now: Iterable[str]) -> dict[str, str]:
    folders: dict[str, set[str]] = {}
    for new, old in moved.items():
        if PurePosixPath(new).name == PurePosixPath(old).name:
            folders.setdefault(PurePosixPath(new).parent.as_posix(), set()).add(PurePosixPath(old).parent.as_posix())
    held, present = set(before), set(now)
    found: dict[str, str] = {}
    for new in present - held - set(moved):
        sources = folders.get(PurePosixPath(new).parent.as_posix(), set())
        if len(sources) == 1:
            old = (PurePosixPath(next(iter(sources))) / PurePosixPath(new).name).as_posix()
            if old in held and old not in present:
                found[new] = old
    return found


def _import_modules(files: Iterable[str], roots: set[str]) -> dict[str, frozenset[str]]:
    prefixes: dict[str, list[tuple[str, ...]]] = {}
    for root in roots:
        prefix = tuple(root.split("."))
        prefixes.setdefault(prefix[0], []).append(prefix)
    found: dict[str, set[str]] = {}
    for file in files:
        path = PurePosixPath(file)
        if path.suffix != ".py":
            continue
        parts = path.with_suffix("").parts
        parts = parts[:-1] if parts[-1] == "__init__" else parts
        for start, part in enumerate(parts):
            for prefix in prefixes.get(part, ()):
                if parts[start : start + len(prefix)] == prefix and all(part.isidentifier() for part in parts[start:]):
                    found.setdefault(".".join(parts[start:]), set()).add(file)
    return {name: frozenset(paths) for name, paths in found.items()}


@dataclass(frozen=True)
class _MovedSettingFiles:
    moved: Mapping[str, str]
    before: Iterable[str]
    now: Iterable[str]


def _import_config(repo: Path, file: str, *, base: str | None) -> importlinter.Config | None:
    folder = str(PurePosixPath(file).parent)
    if base is None:
        return importlinter.read_config(
            lambda name: (repo / name).read_text() if (repo / name).is_file() else None,
            lambda name: config_at.read_toml(repo / name),
            "" if folder == "." else f"{folder}/",
        )
    return importlinter.read_config(
        lambda name: escape_scan.file_at(repo, base, name),
        lambda name: tomllib.loads(escape_scan.file_at(repo, base, name) or ""),
        "" if folder == "." else f"{folder}/",
    )


def _module_origins(repo: Path, base: str, file: str, files: _MovedSettingFiles) -> dict[str, str]:
    current = _import_config(repo, file, base=None)
    previous = _import_config(repo, files.moved.get(file, file), base=base)
    if current is None or previous is None:
        return {}
    present = _import_modules(files.now, current.roots)
    held = _import_modules({*files.before, *files.moved.values()}, previous.roots)
    origins = {next(iter(paths)): name for name, paths in held.items() if len(paths) == 1}
    modules: dict[str, str] = {}
    for name, covered in present.items():
        if len(covered) != 1:
            continue
        old = files.moved.get(next(iter(covered)))
        was = origins.get(old) if old is not None else None
        if old is not None and was is not None and old not in files.now and was not in present:
            modules[name] = was
    return modules


def _moved_import_settings(repo: Path, base: str, files: _MovedSettingFiles, candidates: Iterable[Key]) -> list[tuple[Key, Key]]:
    candidates = tuple(candidates)
    origins = {
        file: _module_origins(repo, base, file, files)
        for file in {file for rule, file in candidates if setting_ignores.parted(rule)[0] == importlinter.IGNORE_SETTING}
    }
    pairs: list[tuple[Key, Key]] = []
    for rule, file in candidates:
        kind, value = setting_ignores.parted(rule)
        if kind != importlinter.IGNORE_SETTING:
            continue
        modules = origins[file]
        importer, separator, imported = unquote(value).partition(" -> ")
        if separator:
            rewritten = (modules.get(importer, importer), modules.get(imported, imported))
            if rewritten != (importer, imported):
                old = (setting_ignores.rule(kind, " -> ".join(rewritten)), files.moved.get(file, file))
                pairs.append(((rule, file), old))
    return pairs


def renamed(repo: Path, base: str, moved: Mapping[str, str]) -> dict[Key, Key]:
    if not moved:
        return {}
    current = setting_scan.read(repo)
    previous = setting_scan.at_commit(repo, base, {moved.get(file, file) for _, file in current})
    candidates = {key for key in current if (key[0], moved.get(key[1], key[1])) not in previous}
    if not candidates:
        return {}
    held = escape_scan.filled_paths_at(repo, base)
    present = [name for name in paths(repo) if (repo / name).is_file()]
    import_pairs = _moved_import_settings(repo, base, _MovedSettingFiles(moved, held, present), candidates)
    now = [name for name in present if (repo / name).stat().st_size]
    moved = {**moved, **_rewritten_in_a_moved_folder(moved, held, now)}
    before = _matched_settings(previous, held)
    after = _matched_settings(candidates, now)
    pairs = [
        (new, old)
        for new, (kind, covered) in after.items()
        if covered and (new[1] in moved or any(name in moved for name in covered))
        for old, (was, held) in before.items()
        if kind == was
        and old[1] == moved.get(new[1], new[1])
        and (old[0], new[1]) not in current
        and len(covered) == len(held)
        and {moved.get(name, name) for name in covered} == held
    ]
    pairs.extend((new, old) for new, old in import_pairs if old in previous and (old[0], new[1]) not in current)
    sources = Counter(old for _, old in pairs)
    targets = Counter(new for new, _ in pairs)
    return {new: old for new, old in pairs if sources[old] == targets[new] == 1}
