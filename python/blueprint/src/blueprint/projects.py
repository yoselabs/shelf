from __future__ import annotations

import json
import re
import subprocess
import tomllib
from dataclasses import dataclass
from fnmatch import fnmatch
from typing import TYPE_CHECKING

from blueprint.engine import ownership
from blueprint.model import as_list, toml_table, walk, without_git_location
from blueprint.model_walk import walk_memo
from blueprint.project_roots import Manifest, Root, Workspace, grouped
from blueprint.sample_data import position
from blueprint.tools import languages, pin_project
from blueprint.tools import node_commands as node_tool
from blueprint.tools import uv as uv_tool

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path

MANIFESTS = ((uv_tool.LANGUAGE, uv_tool.PROJECT), (node_tool.LANGUAGE, node_tool.PROJECT), ("rust", "Cargo.toml"), ("go", "go.mod"))
PROJECT_FILES = tuple(
    ownership.ProjectFile(
        language,
        filename,
        ("project",) if language == uv_tool.LANGUAGE else (),
        "name" if language == node_tool.LANGUAGE else "",
    )
    for language, filename in MANIFESTS
)
_NOT_PROJECT = frozenset({"tests", "test", "examples", "example", "docs", "vendor", "third_party", "testdata"})
_NOT_ROOT = _NOT_PROJECT | {"templates", "template", "vendored"}
_DEPTH = 3
_YAML_ITEM = re.compile(r"""^\s+-\s+['"]?([^'"#\s]+)['"]?\s*(?:#.*)?$""")


@dataclass(frozen=True)
class Project:
    folder: str
    languages: tuple[str, ...]
    workspace: str = ""


@dataclass(frozen=True)
class _Roots:
    value: tuple[Root, ...]


@dataclass(frozen=True)
class _Projects:
    value: tuple[Project, ...]


def _workspace_toml(path: Path) -> dict[str, object]:
    try:
        return tomllib.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except tomllib.TOMLDecodeError as error:
        message = f"{path}: invalid workspace manifest: {error}"
        raise ValueError(message) from error


def workspaces(folder: Path) -> dict[str, Workspace]:
    found: dict[str, Workspace] = {}
    data = _workspace_toml(folder / uv_tool.PROJECT)
    uv = toml_table(data, "tool", uv_tool.TABLE)
    if "workspace" in uv:
        workspace = toml_table(uv, "workspace")
        found[uv_tool.LANGUAGE] = Workspace(
            tuple(str(m) for m in as_list(workspace.get("members"))), tuple(str(m) for m in as_list(workspace.get("exclude")))
        )
    cargo = _workspace_toml(folder / "Cargo.toml")
    if "workspace" in cargo:
        workspace = toml_table(cargo, "workspace")
        found["rust"] = Workspace(
            tuple(str(m) for m in as_list(workspace.get("members"))), tuple(str(m) for m in as_list(workspace.get("exclude")))
        )
    package: object
    try:
        package = json.loads((folder / node_tool.PROJECT).read_text(encoding="utf-8"))
    except FileNotFoundError:
        package = {"name": ""}
    except json.JSONDecodeError as error:
        message = f"{folder / node_tool.PROJECT}: invalid workspace manifest: {error}"
        raise ValueError(message) from error
    declared = package.get("workspaces") if isinstance(package, dict) else None
    if isinstance(declared, dict):
        declared = declared.get("packages")
    patterns = [str(m) for m in as_list(declared)]
    pnpm = _pnpm_patterns(folder / node_tool.WORKSPACE)
    patterns += pnpm or []
    if isinstance(package, dict) and ("workspaces" in package or pnpm is not None):
        found[node_tool.LANGUAGE] = Workspace(
            tuple(m for m in patterns if not m.startswith("!")), tuple(m[1:] for m in patterns if m.startswith("!"))
        )
    return found


def pnpm_packages(path: Path) -> list[str]:
    return [pattern for pattern in _pnpm_patterns(path) or [] if not pattern.startswith("!")]


def _pnpm_patterns(path: Path) -> list[str] | None:
    if not path.is_file():
        return None
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()  # lossy-ok: parse
    found: list[str] | None = None
    inside = False
    for line in lines:
        if re.match(r"^packages\s*:", line):
            found = []
            inside = True
            value = line.partition(":")[2].strip()
            if value.startswith("[") and "]" in value:
                found.extend(item.strip().strip("'\"") for item in value[1 : value.index("]")].split(",") if item.strip().strip("'\""))
                inside = False
        elif inside and line.strip() and not line.startswith((" ", "\t", "#")):
            inside = False
        elif inside and found is not None and (m := _YAML_ITEM.match(line)):
            found.append(m.group(1))
    return found


def python_members(folder: Path) -> dict[str, str]:
    path = folder / uv_tool.PROJECT
    data = tomllib.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
    uv = toml_table(data, "tool", uv_tool.TABLE, "workspace")
    include = [str(m) for m in as_list(uv.get("members"))] if "workspace" in toml_table(data, "tool", uv_tool.TABLE) else ["packages/*"]
    exclude = [str(m) for m in as_list(uv.get("exclude"))]
    return {
        p.parent.name: p.parent.relative_to(folder).as_posix()
        for pattern in include
        for p in sorted(folder.glob(f"{pattern}/pyproject.toml"))
        if p.parent != folder and not _matches(p.parent.relative_to(folder).as_posix(), exclude)
    }


def _matches(folder: str, globs: list[str]) -> bool:
    return any(fnmatch(folder, g.removeprefix("./").rstrip("/")) for g in globs)


def roots(repo: Path, skip: tuple[str, ...] = ()) -> tuple[Root, ...]:
    memo = walk_memo()
    key = (f"project-roots:{skip!r}", repo)
    known = None if memo is None else memo.get(key)
    if isinstance(known, _Roots):
        return known.value
    found = _discover_roots(repo, skip)
    if memo is not None:
        memo[key] = _Roots(found)
    return found


def _discover_roots(repo: Path, skip: tuple[str, ...]) -> tuple[Root, ...]:
    candidates = [
        (manifest.folder, manifest.language)
        for manifest in ownership.manifests(repo, PROJECT_FILES, skip)
        if not any(part in _NOT_ROOT for part in manifest.folder.split("/"))
    ]
    folders = tuple(folder for folder, _ in candidates)
    declarations = {folder: workspaces(repo / folder) for folder in folders}
    return grouped(
        tuple(
            Manifest(folder, language, declarations[folder].get(language))
            for folder, language in candidates
            if position(folder, (".", *folders)) is None
        )
    )


def has_sources(repo: Path, root: Root, found: tuple[Root, ...]) -> bool:
    nested = tuple(r.folder for r in found if r.folder != root.folder and (root.folder == "." or r.folder.startswith(f"{root.folder}/")))
    endings = [suffix for suffix, language in languages.ENDINGS.items() if language == root.language]
    return any(
        not any(path.relative_to(repo).as_posix().startswith(f"{folder}/") for folder in nested)
        for suffix in endings
        for path in walk(repo / root.folder, f"*{suffix}")
    )


def python_tool_only(repo: Path, root: Root, found: tuple[Root, ...]) -> bool:
    if root.language != uv_tool.LANGUAGE or root.workspace:
        return False
    data = tomllib.loads((repo / root.folder / uv_tool.PROJECT).read_text())
    return (pin_project.owns(repo, root.folder) or (bool(data.get("tool")) and "project" not in data)) and not has_sources(
        repo, root, found
    )


def discover(repo: Path, skip: tuple[str, ...] = ()) -> tuple[Project, ...]:
    memo = walk_memo()
    key = (f"projects:{skip!r}", repo)
    known = None if memo is None else memo.get(key)
    if isinstance(known, _Projects):
        return known.value
    found = _discover(repo, skip)
    if memo is not None:
        memo[key] = _Projects(found)
    return found


def _discover(repo: Path, skip: tuple[str, ...]) -> tuple[Project, ...]:
    languages: dict[str, list[str]] = {}
    for root in roots(repo, skip):
        for folder in (root.folder, *root.members):
            if folder == "." or len(folder.split("/")) < _DEPTH:
                languages.setdefault(folder, []).append(root.language)
    order = [language for language, _ in MANIFESTS]
    languages = {folder: sorted(langs, key=order.index) for folder, langs in languages.items()}
    members: dict[str, str] = {}
    for _, root in sorted((order.index(langs[0]), folder) for folder, langs in languages.items()):
        declarations = workspaces(repo / root)
        include = [pattern for workspace in declarations.values() for pattern in workspace.include]
        exclude = [
            pattern for language, workspace in declarations.items() if language != node_tool.LANGUAGE for pattern in workspace.exclude
        ]
        for folder in languages:
            if folder == root:
                continue
            relative = folder if root == "." else folder.removeprefix(f"{root}/")
            inside = root == "." or folder.startswith(f"{root}/")
            if inside and _matches(relative, include) and not _matches(relative, exclude):
                members.setdefault(folder, root)
    return tuple(
        Project(folder, tuple(dict.fromkeys(langs)), members.get(folder, ""))
        for folder, langs in sorted(languages.items())
        if "packages" not in folder.split("/")[:1] or folder in members
    )


def fixture_roots(repo: Path) -> tuple[str, ...]:
    return tuple(project.folder for project in discover(repo))


def locate(path: Path, env: Mapping[str, str]) -> tuple[Path, str]:
    here = path.resolve()
    try:
        top = subprocess.run(
            ["git", "rev-parse", "--show-toplevel"],
            cwd=here,
            capture_output=True,
            text=True,
            check=True,
            timeout=30,
            env=without_git_location(env),
        ).stdout.rstrip("\n")
    except (OSError, subprocess.SubprocessError):
        return here, "."
    root = type(here)(top).resolve()
    if root == here:
        return root, "."
    found = discover(root)
    inside = here.relative_to(root).as_posix()
    holding = [p.folder for p in found if p.folder != "." and (inside == p.folder or inside.startswith(f"{p.folder}/"))]
    return (root, max(holding, key=len)) if holding and len(found) > 1 else (root, ".")
