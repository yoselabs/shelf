from __future__ import annotations

import json
import posixpath
import tomllib
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import TYPE_CHECKING

from blueprint.model_walk import SKIP_DIRS, walk, walk_memo
from blueprint.project_roots import Manifest, grouped
from blueprint.sample_data import position

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence
    from pathlib import Path

    from blueprint.project_roots import Root, Workspace


@dataclass(frozen=True)
class ProjectFile:
    language: str
    filename: str
    project_table: tuple[str, ...] = ()
    project_field: str = ""
    predicate: Callable[[str, tuple[str, ...], str], bool] | None = None


@dataclass(frozen=True)
class Part:
    folder: str
    language: str
    workspace: str


@dataclass(frozen=True)
class _OwnershipParts:
    value: tuple[Part, ...]


@dataclass(frozen=True)
class _OwnershipManifests:
    value: tuple[Manifest, ...]


def manifests(repo: Path, project_files: tuple[ProjectFile, ...], skip: tuple[str, ...] = ()) -> tuple[Manifest, ...]:
    memo = walk_memo()
    key = (f"ownership-manifests:{project_files!r}:{skip!r}", repo)
    known = None if memo is None else memo.get(key)
    if isinstance(known, _OwnershipManifests):
        return known.value
    found = tuple(
        Manifest(path.parent.relative_to(repo).as_posix(), project_file.language, None)
        for project_file in project_files
        for path in walk(repo, project_file.filename, skip=skip)
        if not any(part.startswith(".") for part in path.parent.relative_to(repo).parts)
    )
    if memo is not None:
        memo[key] = _OwnershipManifests(found)
    return found


def _real_project_file(path: Path, project_file: ProjectFile, names: tuple[str, ...], folder: str) -> bool:
    try:
        return _ownership_content(path.read_text(encoding="utf-8"), project_file, names, folder)
    except (tomllib.TOMLDecodeError, json.JSONDecodeError) as error:
        message = f"{path}: invalid project file: {error}"
        raise ValueError(message) from error


def _ownership_content(text: str, project_file: ProjectFile, names: tuple[str, ...], folder: str) -> bool:
    if project_file.predicate is not None:
        return project_file.predicate(text, names, folder)
    if project_file.project_table:
        data: object = tomllib.loads(text)
        for key in project_file.project_table:
            data = data.get(key) if isinstance(data, dict) else None
        return isinstance(data, dict)
    if project_file.project_field:
        data = json.loads(text)
        return isinstance(data, dict) and project_file.project_field in data
    return True


def _part_workspace(manifest: Manifest, declarations: tuple[Manifest, ...]) -> str:
    enclosing = sorted(
        (
            parent
            for parent in declarations
            if parent.language == manifest.language and parent.workspace is not None and parent.relative(manifest.folder) is not None
        ),
        key=lambda parent: len(PurePosixPath(parent.folder).parts),
        reverse=True,
    )
    for parent in enclosing:
        relative = parent.relative(manifest.folder)
        if parent.workspace is not None and relative is not None and parent.workspace.lists(relative):
            return parent.folder
    return ""


def parts(
    repo: Path,
    project_files: tuple[ProjectFile, ...],
    workspace_reader: Callable[[Path], dict[str, Workspace]],
    skip: tuple[str, ...] = (),
    declared: tuple[Part, ...] = (),
) -> tuple[Part, ...]:
    memo = walk_memo()
    key = (f"ownership-parts:{project_files!r}:{workspace_reader!r}:{skip!r}:{declared!r}", repo)
    known = None if memo is None else memo.get(key)
    if isinstance(known, _OwnershipParts):
        return known.value
    found = _discover_ownership_parts(repo, project_files, workspace_reader, skip, declared)
    if memo is not None:
        memo[key] = _OwnershipParts(found)
    return found


def _discover_ownership_parts(
    repo: Path,
    project_files: tuple[ProjectFile, ...],
    workspace_reader: Callable[[Path], dict[str, Workspace]],
    skip: tuple[str, ...] = (),
    declared: tuple[Part, ...] = (),
) -> tuple[Part, ...]:
    candidates = manifests(repo, project_files, skip)
    folders = (".", *(manifest.folder for manifest in candidates))
    candidates = tuple(manifest for manifest in candidates if position(manifest.folder, folders) is None)
    rules = {project_file.language: project_file for project_file in project_files}
    names = _ownership_partition(repo, candidates, skip) if any(rule.predicate for rule in project_files) else {}
    real = tuple(
        manifest
        for manifest in candidates
        if _real_project_file(
            repo / manifest.folder / rules[manifest.language].filename,
            rules[manifest.language],
            names.get((manifest.folder, manifest.language), ()),
            manifest.folder,
        )
    )
    workspace_folders = {
        parent.as_posix() for manifest in candidates for parent in (PurePosixPath(manifest.folder), *PurePosixPath(manifest.folder).parents)
    }
    workspaces = {folder: workspace_reader(repo / folder) for folder in sorted(workspace_folders)}
    declarations = tuple(
        Manifest(folder, language, workspace) for folder, languages in workspaces.items() for language, workspace in languages.items()
    )
    found = tuple(
        Part(manifest.folder, manifest.language, _part_workspace(manifest, declarations))
        for manifest in sorted(real, key=lambda manifest: manifest.folder)
    )
    return _ownership_union(found, declared)


def _ownership_union(found: tuple[Part, ...], declared: tuple[Part, ...]) -> tuple[Part, ...]:
    known = {(part.folder, part.language) for part in found}
    combined = {(part.folder, part.language): part for part in declared if (part.folder, part.language) not in known}
    combined.update({(part.folder, part.language): part for part in found})
    return tuple(sorted(combined.values(), key=lambda part: (part.folder, part.language)))


def _ownership_partition(repo: Path, candidates: tuple[Manifest, ...], skip: tuple[str, ...]) -> dict[tuple[str, str], tuple[str, ...]]:
    paths = tuple(path.relative_to(repo).as_posix() for path in walk(repo, "*", skip=skip))
    return _ownership_partition_names(paths, candidates)


def _ownership_partition_names(paths: tuple[str, ...], candidates: tuple[Manifest, ...]) -> dict[tuple[str, str], tuple[str, ...]]:
    out: dict[tuple[str, str], list[str]] = {}
    for language in {m.language for m in candidates}:
        indexed = {m.folder: Part(m.folder, language, "") for m in candidates if m.language == language}
        for path in paths:
            if holding := owner_from(path, indexed.get):
                relative = path if holding.folder == "." else path[len(holding.folder) + 1 :]
                out.setdefault((holding.folder, language), []).append(relative)
    return {key: tuple(value) for key, value in out.items()}


def roots(
    repo: Path,
    project_files: tuple[ProjectFile, ...],
    workspace_reader: Callable[[Path], dict[str, Workspace]],
    skip: tuple[str, ...] = (),
) -> tuple[Root, ...]:
    candidates = manifests(repo, project_files, skip)
    folders = (".", *(manifest.folder for manifest in candidates))
    candidates = tuple(m for m in candidates if position(m.folder, folders) is None)
    workspace_folders = {
        folder.as_posix() for manifest in candidates for folder in (PurePosixPath(manifest.folder), *PurePosixPath(manifest.folder).parents)
    }
    workspaces = {folder: workspace_reader(repo / folder) for folder in sorted(workspace_folders)}
    declarations = {(m.folder, m.language): m for m in candidates}
    declarations.update(
        {
            (folder, language): Manifest(folder, language, workspace)
            for folder, languages in workspaces.items()
            for language, workspace in languages.items()
        }
    )
    return grouped(tuple(declarations.values()))


def parts_from(
    names: tuple[str, ...],
    read: Callable[[str], str | None],
    project_files: tuple[ProjectFile, ...],
    workspace_reader: Callable[[str, Callable[[str], str | None]], dict[str, Workspace]],
    declared: tuple[Part, ...] = (),
) -> tuple[Part, ...]:
    names = tuple(name for name in names if not any(p in SKIP_DIRS for p in PurePosixPath(name).parts[:-1]))
    candidates = tuple(
        Manifest(PurePosixPath(name).parent.as_posix(), marker.language, None)
        for name in sorted(names)
        for marker in project_files
        if PurePosixPath(name).name == marker.filename
        and not any(p.startswith(".") or p in SKIP_DIRS for p in PurePosixPath(name).parts[:-1])
    )
    folders = (".", *(manifest.folder for manifest in candidates))
    candidates = tuple(m for m in candidates if position(m.folder, folders) is None)
    declarations = tuple(
        Manifest(folder, language, workspace)
        for folder in sorted({p.as_posix() for m in candidates for p in (PurePosixPath(m.folder), *PurePosixPath(m.folder).parents)})
        for language, workspace in workspace_reader(folder, read).items()
    )
    rules = {marker.language: marker for marker in project_files}
    partitioned = _ownership_partition_names(names, candidates) if any(marker.predicate for marker in project_files) else {}
    found = tuple(
        Part(manifest.folder, manifest.language, _part_workspace(manifest, declarations))
        for manifest in candidates
        if _ownership_virtual_project(manifest, rules[manifest.language], partitioned.get((manifest.folder, manifest.language), ()), read)
    )
    return _ownership_union(found, declared)


def _ownership_virtual_project(
    manifest: Manifest,
    marker: ProjectFile,
    names: tuple[str, ...],
    read: Callable[[str], str | None],
) -> bool:
    path = PurePosixPath(manifest.folder) / marker.filename
    text = read(path.as_posix())
    if text is None:
        return False
    try:
        return _ownership_content(text, marker, names, manifest.folder)
    except (tomllib.TOMLDecodeError, json.JSONDecodeError) as error:
        message = f"{path}: invalid project file: {error}"
        raise ValueError(message) from error


def owner(path: str, found: tuple[Part, ...]) -> Part | None:
    indexed: dict[str, Part] = {}
    for part in found:
        indexed.setdefault(_ownership_path(part.folder), part)
    return owner_from(path, indexed.get)


def _ownership_path(path: str) -> str:
    folder = "/".join(component for component in path.split("/") if component and component != ".")
    prefix = "//" if path.startswith("//") and not path.startswith("///") else "/" if path.startswith("/") else ""
    return f"{prefix}{folder}" or "."


def owner_from(path: str, lookup: Callable[[str], Part | None]) -> Part | None:
    folder = _ownership_path(path)
    while folder and folder != ".":
        if part := lookup(folder):
            return part
        parent = posixpath.dirname(folder)
        if parent == folder:
            return None
        folder = parent
    return lookup(".")


def owned(part: Part, files: Sequence[str], found: tuple[Part, ...]) -> tuple[str, ...]:
    indexed: dict[str, Part] = {}
    for candidate in found:
        indexed.setdefault(_ownership_path(candidate.folder), candidate)
    return tuple(path for path in files if (holding := owner_from(path, indexed.get)) is not None and holding.folder == part.folder)
