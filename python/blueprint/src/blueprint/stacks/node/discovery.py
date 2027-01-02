from __future__ import annotations

import json
import re
from pathlib import PurePosixPath
from typing import TYPE_CHECKING

from blueprint.engine import ownership
from blueprint.engine.ownership import Part, ProjectFile
from blueprint.model_walk import as_strs, toml_table
from blueprint.project_roots import Workspace
from blueprint.sample_data import position
from blueprint.stacks.node.tools.node_commands import workspace_patterns

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path


def _node_runtime_project(text: str, names: tuple[str, ...], folder: str) -> bool:
    ancestors = tuple(path.as_posix() for path in (PurePosixPath(folder), *PurePosixPath(folder).parents))
    if position(folder, ancestors) is not None:
        return False
    parsed: object = json.loads(text)
    if not isinstance(parsed, dict):
        return False
    data = toml_table(parsed)
    if data.get("name") or data.get("dependencies"):
        return True
    if ("pnpm-workspace.yaml" in names or data.get("workspaces")) and (
        isinstance(data.get("vitest"), dict) or any(name.startswith(("vitest.config.", "vite.config.")) for name in names)
    ):
        return True
    scripts = toml_table(data, "scripts")
    if isinstance(scripts, dict) and {"test", "start", "dev", "serve"} & scripts.keys():
        return True
    return any(
        PurePosixPath(name).suffix in {".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".mts", ".cts"}
        and ".config." not in name
        and not any(p.startswith(".") for p in PurePosixPath(name).parts)
        for name in names
    )


PROJECT_FILE = ProjectFile("node", "package.json", predicate=_node_runtime_project)

_NODE_CODE_TOOLS = frozenset({"typescript", "vitest", "jest", "mocha", "ava", "tap", "@playwright/test"})
_NODE_TEST_SCRIPT = re.compile(r"\b(?:test|vitest|jest|mocha|tsc)\b")
_NODE_FRAMEWORKS = frozenset(
    {"react", "vue", "svelte", "solid-js", "preact", "next", "nuxt", "astro", "vite", "express", "fastify", "koa", "hono", "@angular/core"}
)
_NODE_RUN_SCRIPTS = frozenset({"dev", "start", "serve", "preview"})


def tooling_only(manifest: Path) -> bool:
    try:
        data = toml_table(json.loads(manifest.read_text(encoding="utf-8")))
    except json.JSONDecodeError as error:
        message = f"{manifest}: invalid project file: {error}"
        raise ValueError(message) from error
    if not isinstance(data, dict) or (manifest.parent / "tsconfig.json").is_file():
        return False
    scripts = toml_table(data, "scripts")
    if not isinstance(scripts, dict) or not scripts:
        return False
    deps = {k for table in ("dependencies", "devDependencies") for k in toml_table(data, table)}
    runs = _NODE_RUN_SCRIPTS & set(scripts)
    return (
        not data.get("dependencies")
        and not runs
        and not (_NODE_CODE_TOOLS | _NODE_FRAMEWORKS) & deps
        and not any(_NODE_TEST_SCRIPT.search(f"{k} {v}") for k, v in scripts.items())
    )


def workspace_from(folder: str, read: Callable[[str], str | None]) -> dict[str, Workspace]:
    text = read((PurePosixPath(folder) / "package.json").as_posix())
    try:
        data = json.loads(text) if text is not None else {}
    except json.JSONDecodeError as error:
        message = f"{PurePosixPath(folder) / 'package.json'}: invalid workspace manifest: {error}"
        raise ValueError(message) from error
    declared = data.get("workspaces") if isinstance(data, dict) else None
    if isinstance(declared, dict):
        declared = declared.get("packages")
    patterns = as_strs(declared)
    pnpm = read((PurePosixPath(folder) / "pnpm-workspace.yaml").as_posix())
    members = workspace_patterns(pnpm) if pnpm is not None else None
    patterns.extend(members or [])
    if declared is None and members is None:
        return {}
    return {"node": Workspace(tuple(p for p in patterns if not p.startswith("!")), tuple(p[1:] for p in patterns if p.startswith("!")))}


def workspaces(folder: Path) -> dict[str, Workspace]:
    def read(name: str) -> str | None:
        path = folder / name
        return path.read_text(encoding="utf-8") if path.is_file() else None

    return workspace_from(".", read)


def parts(repo: Path, skip: tuple[str, ...] = (), declared: tuple[Part, ...] = ()) -> tuple[Part, ...]:
    return ownership.parts(repo, (PROJECT_FILE,), workspaces, skip, declared)


def part(repo: Path, folder: str, skip: tuple[str, ...] = ()) -> Part:
    return next((part for part in parts(repo, skip) if part.folder == folder), Part(folder, "node", ""))
