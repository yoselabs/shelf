from __future__ import annotations

import configparser
import posixpath
import tomllib
from collections import Counter
from fnmatch import fnmatchcase
from typing import TYPE_CHECKING

from blueprint import approvals, escape_scan, parts_folder, sample_data
from blueprint.config_at import reaches
from blueprint.floor.judge import fixtures, one_file, paths, under
from blueprint.projects import fixture_roots
from blueprint.tools import floor_biome, setting_extra, setting_ignores

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping
    from pathlib import Path

    from blueprint.escape_scan import Key
    from blueprint.listing import FileListing


def _ignores_in(path: str, data: bytes) -> Counter[Key]:
    text = data.decode("utf-8-sig", errors="replace")  # lossy-ok: detect
    try:
        found = setting_ignores.rules(path, text)
    except (tomllib.TOMLDecodeError, configparser.Error) as exc:
        message = f"{path} cannot be read, so its ignores cannot be judged: {exc}"
        raise ValueError(message) from exc
    return Counter((rule, path) for rule in found)


def _approved_for_the_floor(repo: Path, found: Key, granted: Mapping[tuple[str, str], int]) -> bool:
    rule, path = found
    key, value = setting_ignores.parted(rule)
    name, _, code = value.rpartition(":")
    if key == setting_ignores.RUFF_PER_FILE:
        return (f"ignore:{code}", one_file(repo, posixpath.dirname(path), name)) in granted
    return key == setting_ignores.PYREFLY_ERRORS and (f"floor:{key}.{name}", path) in granted


def _holds_settings(path: str, skipped: tuple[str, ...]) -> bool:
    parts = path.split("/")
    named = posixpath.basename(path) in setting_ignores.NAMES or setting_extra.holds(posixpath.basename(path))
    return named and floor_biome.INSTALLED not in parts and not path.startswith(f"{parts_folder.FOLDER}/") and not under(path, skipped)


def matching(path: str, pattern: str, files: Iterable[str]) -> frozenset[str]:
    target = posixpath.normpath(posixpath.join(posixpath.dirname(path), pattern))
    return frozenset(name for name in files if reaches(target, name) or fnmatchcase(name, target))


def sample_only(repo: Path, keys: Iterable[Key]) -> frozenset[Key]:
    exclusions = {key: pattern for key in keys if (pattern := setting_ignores.excluded_path(key[0])) is not None}
    if not exclusions:
        return frozenset()
    roots = fixture_roots(repo)
    files = [name for name in paths(repo) if (repo / name).is_file()]
    out: set[Key] = set()
    for key, pattern in exclusions.items():
        covered = matching(key[1], pattern, files)
        if covered and all(sample_data.position(name, roots) is not None for name in covered):
            out.add(key)
    return frozenset(out)


def read(repo: Path, files: FileListing | None = None) -> Counter[Key]:
    found = paths(repo) if files is None else sorted({*files.tracked, *files.untracked})
    skipped = fixtures(repo)
    out: Counter[Key] = Counter()
    for name in found:
        if _holds_settings(name, skipped) and (repo / name).is_file():
            out += _ignores_in(name, (repo / name).read_bytes())
    return out


def measure(repo: Path, files: FileListing | None = None) -> Counter[Key]:
    granted = approvals.granted(repo, approvals.local_today())
    out = read(repo, files)
    free = sample_only(repo, out)
    return Counter({key: n for key, n in out.items() if key not in free and not _approved_for_the_floor(repo, key, granted)})


def at_commit(repo: Path, commit: str, paths: Iterable[str]) -> Counter[Key]:
    out: Counter[Key] = Counter()
    for path, data in escape_scan.blobs(repo, commit, [p for p in paths if p]):
        out += _ignores_in(path, data)
    return out
