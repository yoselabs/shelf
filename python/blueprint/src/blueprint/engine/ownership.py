from __future__ import annotations

import json
import tomllib
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import TYPE_CHECKING

from blueprint.model_walk import walk, walk_memo
from blueprint.project_roots import Manifest
from blueprint.sample_data import position

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence
    from pathlib import Path

    from blueprint.project_roots import Workspace


@dataclass(frozen=True)
class ProjectFile:
    language: str
    filename: str
    project_table: tuple[str, ...] = ()
    project_field: str = ""


@dataclass(frozen=True)
class Part:
    folder: str
    language: str
    workspace: str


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


def _real_project_file(path: Path, project_file: ProjectFile) -> bool:
    try:
        return _project_file_content(path, project_file)
    except (tomllib.TOMLDecodeError, json.JSONDecodeError) as error:
        message = f"{path}: invalid project file: {error}"
        raise ValueError(message) from error


def _project_file_content(path: Path, project_file: ProjectFile) -> bool:
    if project_file.project_table:
        data: object = tomllib.loads(path.read_text(encoding="utf-8"))
        for key in project_file.project_table:
            data = data.get(key) if isinstance(data, dict) else None
        return isinstance(data, dict)
    if project_file.project_field:
        data = json.loads(path.read_text(encoding="utf-8"))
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
) -> tuple[Part, ...]:
    candidates = manifests(repo, project_files, skip)
    folders = (".", *(manifest.folder for manifest in candidates))
    candidates = tuple(manifest for manifest in candidates if position(manifest.folder, folders) is None)
    rules = {project_file.language: project_file for project_file in project_files}
    real = tuple(
        manifest
        for manifest in candidates
        if _real_project_file(repo / manifest.folder / rules[manifest.language].filename, rules[manifest.language])
    )
    workspace_folders = {
        parent.as_posix() for manifest in candidates for parent in (PurePosixPath(manifest.folder), *PurePosixPath(manifest.folder).parents)
    }
    workspaces = {folder: workspace_reader(repo / folder) for folder in sorted(workspace_folders)}
    declarations = tuple(
        Manifest(folder, language, workspace) for folder, languages in workspaces.items() for language, workspace in languages.items()
    )
    return tuple(
        Part(manifest.folder, manifest.language, _part_workspace(manifest, declarations))
        for manifest in sorted(real, key=lambda manifest: manifest.folder)
    )


def owner(path: str, found: tuple[Part, ...]) -> Part | None:
    rel = PurePosixPath(path)
    holding = (part for part in found if rel.is_relative_to(PurePosixPath(part.folder)))
    return max(holding, key=lambda part: len(PurePosixPath(part.folder).parts), default=None)


def owned(part: Part, files: Sequence[str], found: tuple[Part, ...]) -> tuple[str, ...]:
    return tuple(path for path in files if (holding := owner(path, found)) is not None and holding.folder == part.folder)
