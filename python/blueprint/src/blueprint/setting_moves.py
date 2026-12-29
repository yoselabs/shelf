from __future__ import annotations

import re
from collections import Counter
from pathlib import PurePosixPath
from typing import TYPE_CHECKING
from urllib.parse import unquote

from blueprint import escape_scan, setting_scan
from blueprint.floor.judge import paths
from blueprint.tools import setting_ignores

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


def renamed(repo: Path, base: str, moved: Mapping[str, str]) -> dict[Key, Key]:
    if not moved:
        return {}
    current = setting_scan.read(repo)
    previous = setting_scan.at_commit(repo, base, {moved.get(file, file) for _, file in current})
    candidates = {key for key in current if (key[0], moved.get(key[1], key[1])) not in previous}
    if not candidates:
        return {}
    held = escape_scan.filled_paths_at(repo, base)
    now = [name for name in paths(repo) if (repo / name).is_file() and (repo / name).stat().st_size]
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
    sources = Counter(old for _, old in pairs)
    targets = Counter(new for new, _ in pairs)
    return {new: old for new, old in pairs if sources[old] == targets[new] == 1}
