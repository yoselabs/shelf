from __future__ import annotations

import json
import re
import subprocess
import tomllib
from dataclasses import dataclass
from fnmatch import fnmatch
from typing import TYPE_CHECKING

from blueprint.model import as_list, toml_table, walk, without_git_location
from blueprint.sample_data import position
from blueprint.tools import node_commands as node_tool
from blueprint.tools import uv as uv_tool

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path

MANIFESTS = ((uv_tool.LANGUAGE, uv_tool.PROJECT), (node_tool.LANGUAGE, node_tool.PROJECT), ("rust", "Cargo.toml"), ("go", "go.mod"))
_NOT_PROJECT = frozenset({"tests", "test", "examples", "example", "docs", "vendor", "third_party", "testdata"})
_DEPTH = 3
_YAML_ITEM = re.compile(r"""^\s+-\s+['"]?([^'"#\s]+)['"]?\s*(?:#.*)?$""")


@dataclass(frozen=True)
class Project:
    folder: str
    languages: tuple[str, ...]
    workspace: str = ""


def _members(folder: Path) -> tuple[list[str], list[str]]:
    include: list[str] = []
    exclude: list[str] = []
    data: dict[str, object]
    try:
        data = tomllib.loads((folder / uv_tool.PROJECT).read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError):
        data = {}
    uv = toml_table(toml_table(toml_table(data, "tool"), uv_tool.TABLE), "workspace")
    include += [str(m) for m in as_list(uv.get("members"))]
    exclude += [str(m) for m in as_list(uv.get("exclude"))]
    cargo: dict[str, object]
    try:
        cargo = toml_table(tomllib.loads((folder / "Cargo.toml").read_text(encoding="utf-8")), "workspace")
    except (OSError, tomllib.TOMLDecodeError):
        cargo = {}
    include += [str(m) for m in as_list(cargo.get("members"))]
    exclude += [str(m) for m in as_list(cargo.get("exclude"))]
    package: object
    try:
        package = json.loads((folder / node_tool.PROJECT).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        package = {"name": ""}
    declared = package.get("workspaces") if isinstance(package, dict) else None
    if isinstance(declared, dict):
        declared = declared.get("packages")
    include += [str(m) for m in declared] if isinstance(declared, list) else []
    include += pnpm_packages(folder / node_tool.WORKSPACE)
    return include, exclude


def pnpm_packages(path: Path) -> list[str]:
    if not path.is_file():
        return []
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()  # lossy-ok: parse
    found: list[str] = []
    inside = False
    for line in lines:
        if re.match(r"^packages\s*:", line):
            inside = True
            value = line.partition(":")[2].strip()
            if value.startswith("[") and "]" in value:
                found.extend(
                    item.strip().strip("'\"")
                    for item in value[1 : value.index("]")].split(",")
                    if item.strip().strip("'\"") and not item.strip().strip("'\"").startswith("!")
                )
                inside = False
        elif inside and line.strip() and not line.startswith((" ", "\t", "#")):
            inside = False
        elif inside and (m := _YAML_ITEM.match(line)) and not m.group(1).startswith("!"):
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


def discover(repo: Path, skip: tuple[str, ...] = ()) -> tuple[Project, ...]:
    languages: dict[str, list[str]] = {}
    for language, manifest in MANIFESTS:
        for path in walk(repo, manifest, _DEPTH, skip):
            rel = path.parent.relative_to(repo).as_posix() or "."
            if not _NOT_PROJECT & set(rel.split("/")):
                languages.setdefault(rel, []).append(language)
    roots = tuple(languages)
    languages = {folder: langs for folder, langs in languages.items() if position(folder, roots) is None}
    members: dict[str, str] = {}
    for root in languages:
        include, exclude = _members(repo / root)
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
