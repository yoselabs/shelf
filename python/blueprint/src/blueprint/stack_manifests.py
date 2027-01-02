from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

from blueprint import sample_data, shell_tests
from blueprint.model_walk import dockerfiles, python_folder, walk, walk_memo
from blueprint.projects import fixture_roots, python_tool_only, roots
from blueprint.stacks.node.tools import typescript as typescript_tool
from blueprint.tools import pin_project
from blueprint.tools import uv as uv_tool

COMPOSE_FILES = ("compose.yml", "compose.yaml", "docker-compose.yml", "docker-compose.yaml")


_SHELL_MIN_LINES = 10
_FIXTURE_FOLDERS = frozenset({"tests", "test", "__tests__", "evals", "eval", "bench", "benchmarks", "fixtures", "testdata"})


def _shell_scripts(repo: Path, skip: tuple[str, ...]) -> list[str]:
    scripts = [p for p in walk(repo, "*.sh", None, (*skip, ".beads/hooks")) if not _FIXTURE_FOLDERS & set(p.relative_to(repo).parts[:-1])]
    tests = [repo / rel for rel in shell_tests.files(repo, skip)]
    if (
        len(scripts) == 1 and not tests and len(scripts[0].read_text(encoding="utf-8", errors="replace").splitlines()) < _SHELL_MIN_LINES
    ):  # lossy-ok: parse
        return []
    return [p.relative_to(repo).as_posix() for p in (*scripts, *tests)]


_NODE_CODE_TOOLS = frozenset({"typescript", "vitest", "jest", "mocha", "ava", "tap", "@playwright/test"})
_NODE_TEST_SCRIPT = re.compile(r"\b(?:test|vitest|jest|mocha|tsc)\b")
_NODE_FRAMEWORKS = frozenset(
    {"react", "vue", "svelte", "solid-js", "preact", "next", "nuxt", "astro", "vite", "express", "fastify", "koa", "hono", "@angular/core"}
)
_NODE_RUN_SCRIPTS = frozenset({"dev", "start", "serve", "preview"})


def _builds_tooling_only(manifest: Path) -> bool:
    try:
        data = json.loads(manifest.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    if not isinstance(data, dict) or (manifest.parent / typescript_tool.TSCONFIG).is_file():
        return False
    scripts = data.get("scripts")
    if not isinstance(scripts, dict) or not scripts:
        return False
    deps = {k for table in ("dependencies", "devDependencies") if isinstance(data.get(table), dict) for k in data[table]}
    runs = _NODE_RUN_SCRIPTS & set(scripts)
    return (
        not data.get("dependencies")
        and not runs
        and not (_NODE_CODE_TOOLS | _NODE_FRAMEWORKS) & deps
        and not any(_NODE_TEST_SCRIPT.search(f"{k} {v}") for k, v in scripts.items())
    )


NODE_MANIFEST_DEPTH = 6


@dataclass(frozen=True)
class _Manifests:
    value: dict[str, list[str]]


def manifest_files(repo: Path, skip: tuple[str, ...]) -> dict[str, list[str]]:
    memo = walk_memo()
    key = (f"stack-manifests:{skip!r}", repo)
    known = None if memo is None else memo.get(key)
    if isinstance(known, _Manifests):
        return {stack: list(files) for stack, files in known.value.items()}
    found = _manifest_files(repo, skip)
    if memo is not None:
        memo[key] = _Manifests({stack: list(files) for stack, files in found.items()})
    return found


def _manifest_files(repo: Path, skip: tuple[str, ...]) -> dict[str, list[str]]:
    found: dict[str, list[str]] = {}
    manifest_skip = (*skip, ".*", "*/.*")
    found_roots = roots(repo, manifest_skip)
    python_roots = [
        root.folder for root in found_roots if root.language == uv_tool.LANGUAGE and not python_tool_only(repo, root, found_roots)
    ]
    folders = python_roots if len(python_roots) > 1 else [folder] if (folder := python_folder(repo, manifest_skip)) is not None else []
    folders = [folder for folder in folders if folder in python_roots]
    if python_roots and len(python_roots) < len([root for root in found_roots if root.language == uv_tool.LANGUAGE]):
        folders = python_roots
    for folder in folders:
        prefix = "" if folder == "." else f"{folder}/"
        locked = (repo / prefix / uv_tool.LOCK).is_file()
        found.setdefault("python-uv" if locked else "python", []).extend(
            [f"{prefix}pyproject.toml", *([f"{prefix}uv.lock"] if locked else [])]
        )
    dotnet = [*walk(repo, "*.sln", 2, skip), *walk(repo, "*.slnx", 2, skip), *walk(repo, "*.csproj", 3, skip)]
    if dotnet:
        found["dotnet"] = [p.relative_to(repo).as_posix() for p in dotnet]
    if flakes := walk(repo, "flake.nix", 3, skip):
        found["nix"] = [p.relative_to(repo).as_posix() for p in flakes]
    if composes := [p for pattern in COMPOSE_FILES for p in walk(repo, pattern, 3, skip)]:
        found["compose"] = sorted(p.relative_to(repo).as_posix() for p in composes)
    if images := dockerfiles(repo, skip):
        found["dockerfile"] = [p.relative_to(repo).as_posix() for p in images]
    for stack, manifest in (("node", "package.json"), ("go", "go.mod"), ("rust", "Cargo.toml")):
        if manifests := walk(repo, manifest, NODE_MANIFEST_DEPTH if stack == "node" else 2, manifest_skip):
            files = sorted((p.relative_to(repo).as_posix() for p in manifests), key=lambda rel: (rel.count("/"), rel))
            if stack != "node":
                found[stack] = files
                continue
            tools = [f for f in files if _builds_tooling_only(repo / f)]
            if apps := [f for f in files if f not in tools]:
                found["node"] = apps
            if tools:
                found["node-tooling"] = tools
    if scripts := _shell_scripts(repo, skip):
        found["shell"] = scripts
    fixtures = fixture_roots(repo)
    return {
        stack: kept
        for stack, files in found.items()
        if (kept := files if stack == "shell" else [rel for rel in files if sample_data.position(rel, fixtures) is None])
    }


def manifest_roots(found: dict[str, list[str]]) -> tuple[tuple[str, str], ...]:
    return tuple((s, str(Path(files[0]).parent)) for s, files in found.items() if s in {"node", "node-tooling", "python", "python-uv"})


def manifest_folders(found: dict[str, list[str]]) -> tuple[tuple[str, str], ...]:
    code = {"node", "node-tooling", "python", "python-uv"}
    return tuple((s, f) for s, files in found.items() if s in code for f in dict.fromkeys(str(Path(p).parent) for p in files))


def detect_stacks(repo: Path, skip: tuple[str, ...] = ()) -> tuple[str, ...]:
    return tuple(manifest_files(repo, skip))


def stack_file_list(repo: Path, stack: str, skip: tuple[str, ...] = ()) -> list[str]:
    return manifest_files(repo, skip).get(stack, [])


def detected_stack_roots(repo: Path) -> tuple[tuple[str, str], ...]:
    return manifest_roots(manifest_files(repo, ()))


def python_stack_folder(repo: Path) -> str:
    roots = dict(detected_stack_roots(repo))
    return roots.get("python-uv") or roots.get("python") or pin_project.existing(repo) or "."


def recipe_project_manifest(repo: Path) -> str:
    folder = python_stack_folder(repo)
    return (Path(folder if folder in uv_tool.MEMBER_ROOTS or folder in pin_project.FOLDERS else ".") / uv_tool.PROJECT).as_posix()
