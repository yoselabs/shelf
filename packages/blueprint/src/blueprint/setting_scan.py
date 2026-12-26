from __future__ import annotations

import configparser
import posixpath
import tomllib
from collections import Counter
from typing import TYPE_CHECKING

from blueprint import approvals, escape_scan, parts_folder
from blueprint.floor.judge import fixtures, one_file, paths, under
from blueprint.tools import floor_biome, setting_ignores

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
    named = posixpath.basename(path) in setting_ignores.NAMES
    return named and floor_biome.INSTALLED not in parts and not path.startswith(f"{parts_folder.FOLDER}/") and not under(path, skipped)


def measure(repo: Path, files: FileListing | None = None) -> Counter[Key]:
    granted = approvals.granted(repo, approvals.local_today())
    found = paths(repo) if files is None else sorted({*files.tracked, *files.untracked})
    skipped = fixtures(repo, approvals.local_today())
    out: Counter[Key] = Counter()
    for name in found:
        if _holds_settings(name, skipped) and (repo / name).is_file():
            out += _ignores_in(name, (repo / name).read_bytes())
    return Counter({key: n for key, n in out.items() if not _approved_for_the_floor(repo, key, granted)})


def at_commit(repo: Path, commit: str, paths: Iterable[str]) -> Counter[Key]:
    out: Counter[Key] = Counter()
    for path, data in escape_scan.blobs(repo, commit, [p for p in paths if p]):
        out += _ignores_in(path, data)
    return out
