from __future__ import annotations

import posixpath
import re
from dataclasses import dataclass
from typing import TYPE_CHECKING

from blueprint import code_files, config_at, import_moves, shelf_manifest_scan, shelf_sources
from blueprint.names import canonical_name

if TYPE_CHECKING:
    from collections.abc import Iterable
    from pathlib import Path

_REQUIREMENT_NAME = re.compile(r"^\s*([A-Za-z0-9][A-Za-z0-9._-]*)")
_MANIFEST = "pyproject.toml"


@dataclass(frozen=True)
class Found:
    file: str
    old: str
    new: str
    sites: tuple[import_moves.Site, ...]


def _manifest_names(data: dict[str, object]) -> set[str]:
    named = {canonical_name(name) for name in shelf_sources.sources(data)}
    for _, requirement in shelf_manifest_scan.requirement_values(data):
        match = _REQUIREMENT_NAME.match(requirement)
        if match:
            named.add(canonical_name(match.group(1)))
    return named


def _folder_of(file: str, folders: list[str]) -> str:
    return max((f for f in folders if f == "." or file.startswith(f"{f}/")), key=len, default=".")


def concerned(renamed: dict[str, str], moved: dict[str, dict[str, str]], names: set[str]) -> list[dict[str, str]]:
    return [
        modules for old, modules in sorted(moved.items()) if canonical_name(old) in names or canonical_name(renamed.get(old, "")) in names
    ]


def _manifests(repo: Path) -> list[str]:
    return [m for m in config_at.files_under(repo, ".", (_MANIFEST,)) if posixpath.basename(m) == _MANIFEST]


def scan(repo: Path, wanted: Iterable[tuple[str, dict[str, str]]], manifests: list[str] | None = None) -> list[Found]:
    folders = [posixpath.dirname(m) or "." for m in (_manifests(repo) if manifests is None else manifests)]
    found: list[Found] = []
    for folder, modules in wanted:
        for file in code_files.authored(config_at.grep(repo, re.escape(modules["old"]), folder, (".py",)), repo):
            if _folder_of(file, folders) != folder:
                continue
            try:
                sites = import_moves.find((repo / file).read_text(encoding="utf-8"), modules["old"], modules["new"])
            except UnicodeDecodeError as error:
                sites = (import_moves.unreadable(modules["old"], error.reason),)
            if sites:
                found.append(Found(file, modules["old"], modules["new"], sites))
    return sorted(found, key=lambda f: f.file)


def survey(repo: Path, manifests: list[str]) -> list[Found]:
    renamed, moved = shelf_sources.renamed(), shelf_sources.renamed_imports()
    wanted = [
        (posixpath.dirname(manifest) or ".", modules)
        for manifest in manifests
        for modules in concerned(renamed, moved, _manifest_names(config_at.read_toml(repo / manifest)))
    ]
    return scan(repo, wanted, manifests)


def _line(file: str, site: import_moves.Site) -> str:
    step = f"`{site.before}` -> `{site.after}`" if site.after is not None else f"`{site.before}`: {site.why}"
    return f"{file}:{site.line} {step}"


def moves(found: list[Found]) -> list[str]:
    return [_line(f.file, s) for f in found for s in f.sites if s.mechanical]


def by_hand(found: list[Found]) -> list[str]:
    return [_line(f.file, s) for f in found for s in f.sites if not s.mechanical]
