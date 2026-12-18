"""Projects (ADR 0036): a folder with its own manifest, found by the manifest and never by a blueprint file.

A project is a single project, a workspace member, `backend/` or `frontend/`: the unit a waiver, an override or an edge is scoped to
(`project = "<folder>"`), and the unit the gate tags its output with. A stack names a language toolchain; a uv or pnpm workspace has
many projects in one stack, so a stack cannot be the scope. Stdlib only, as the whole engine is.
"""

from __future__ import annotations

import json
import re
import subprocess
import tomllib
from dataclasses import dataclass
from fnmatch import fnmatch
from typing import TYPE_CHECKING

from blueprint.model import as_list, toml_table, walk, without_git_location

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path

# The manifest that makes a folder a project, per language.
MANIFESTS = (("python", "pyproject.toml"), ("node", "package.json"), ("rust", "Cargo.toml"), ("go", "go.mod"))
# A path with one of these folders in it holds samples, vendored code or docs: never the repo's own project.
_NOT_PROJECT = frozenset({"tests", "test", "fixtures", "examples", "example", "docs", "vendor", "third_party", "testdata"})
# Manifests two folders down count (`packages/lib`, `apps/web`).
_DEPTH = 3
_YAML_ITEM = re.compile(r"""^\s+-\s+['"]?([^'"#\s]+)['"]?\s*(?:#.*)?$""")


@dataclass(frozen=True)
class Project:
    """A folder ("." for the root) with its manifests' languages; `workspace` is the folder of the workspace it is a member of, or ''."""

    folder: str
    languages: tuple[str, ...]
    workspace: str = ""


def _members(folder: Path) -> tuple[list[str], list[str]]:
    """The member globs and the excluded globs a workspace root at `folder` declares: uv, npm/yarn, pnpm and cargo."""
    include: list[str] = []
    exclude: list[str] = []
    data: dict[str, object]
    try:
        data = tomllib.loads((folder / "pyproject.toml").read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError):
        data = {}
    uv = toml_table(toml_table(toml_table(data, "tool"), "uv"), "workspace")
    include += [str(m) for m in as_list(uv.get("members"))]
    exclude += [str(m) for m in as_list(uv.get("exclude"))]
    cargo: dict[str, object]
    try:
        cargo = toml_table(tomllib.loads((folder / "Cargo.toml").read_text(encoding="utf-8")), "workspace")
    except (OSError, tomllib.TOMLDecodeError):
        cargo = {}
    include += [str(m) for m in as_list(cargo.get("members"))]
    exclude += [str(m) for m in as_list(cargo.get("exclude"))]
    package: object  # parsed JSON
    try:
        package = json.loads((folder / "package.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        package = {"name": ""}
    declared = package.get("workspaces") if isinstance(package, dict) else None
    if isinstance(declared, dict):
        declared = declared.get("packages")
    include += [str(m) for m in declared] if isinstance(declared, list) else []
    include += _pnpm_packages(folder / "pnpm-workspace.yaml")
    return include, exclude


def _pnpm_packages(path: Path) -> list[str]:
    """The `packages:` list of a pnpm-workspace.yaml, read line by line (no YAML parser in the engine); `!glob` entries are left out."""
    if not path.is_file():
        return []
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()  # lossy-ok: parse: matched line by line, never stored
    found: list[str] = []
    inside = False
    for line in lines:
        if re.match(r"^packages\s*:", line):
            inside = True
        elif inside and line.strip() and not line.startswith((" ", "\t", "#")):
            inside = False
        elif inside and (m := _YAML_ITEM.match(line)) and not m.group(1).startswith("!"):
            found.append(m.group(1))
    return found


def _matches(folder: str, globs: list[str]) -> bool:
    return any(fnmatch(folder, g.removeprefix("./").rstrip("/")) for g in globs)


def discover(repo: Path, skip: tuple[str, ...] = ()) -> tuple[Project, ...]:
    """Every project of `repo`, sorted by folder: a manifest within two folders of the root, a workspace's members included.

    A folder under `packages/` (or any other) counts when it holds a manifest and is not a sample, fixture or dependency; `packages/*`
    folders that no workspace names are libraries of another repo layout and were never judged, so they stay out as before.
    """
    languages: dict[str, list[str]] = {}
    for language, manifest in MANIFESTS:
        for path in walk(repo, manifest, _DEPTH, skip):
            rel = path.parent.relative_to(repo).as_posix() or "."
            if not _NOT_PROJECT & set(rel.split("/")):
                languages.setdefault(rel, []).append(language)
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


def locate(path: Path, env: Mapping[str, str]) -> tuple[Path, str]:
    """`(repo root, project folder)` for a folder inside a repo: the git top level, and the deepest project folder holding `path`.

    The folder is "." at the root, for a path no project holds, and in a repo with a single project: only a repo with several
    projects judges less than the whole of it when run from inside one. Outside a git repo the path itself is the root.
    """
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
        ).stdout.rstrip("\n")  # a folder name may end in whitespace: only git's own newline goes
    except (OSError, subprocess.SubprocessError):
        return here, "."
    root = type(here)(top).resolve()
    if root == here:
        return root, "."
    found = discover(root)
    inside = here.relative_to(root).as_posix()
    holding = [p.folder for p in found if p.folder != "." and (inside == p.folder or inside.startswith(f"{p.folder}/"))]
    return (root, max(holding, key=len)) if holding and len(found) > 1 else (root, ".")
