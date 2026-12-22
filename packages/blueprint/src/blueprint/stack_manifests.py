"""Stack manifests (ADR 0034): which stacks a repo has and the folder each one's manifest sits in, found from the files.

Split out of profile.py (shelf-nbmm.65): detection by manifest is its own unit, and `profile` keeps what a repo declares.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from blueprint.model_walk import dockerfiles, python_folder, walk
from blueprint.tools import typescript as typescript_tool
from blueprint.tools import uv as uv_tool

# Compose files by name; a repo with many (one per service folder) still gets one `compose` table.
COMPOSE_FILES = ("compose.yml", "compose.yaml", "docker-compose.yml", "docker-compose.yaml")


# A shell stack is two or more scripts, or one long enough to hold logic; a lone `exec` wrapper is not one. Scripts count at any depth
# (a stack must not hang on which folder one file sits in), and so do bats tests, which are shell tests.
# bd writes its own hook shims under .beads/hooks. A script under a tests, evals or bench folder is data of that suite (a fixture a
# test runs), not repo tooling: it does not switch the shell standard on (fda, a2kay and shelf each overrode this).
_SHELL_MIN_LINES = 10
_FIXTURE_FOLDERS = frozenset({"tests", "test", "__tests__", "evals", "eval", "bench", "benchmarks", "fixtures", "testdata"})


def _shell_scripts(repo: Path, skip: tuple[str, ...]) -> list[str]:
    scripts = [p for p in walk(repo, "*.sh", None, (*skip, ".beads/hooks")) if not _FIXTURE_FOLDERS & set(p.relative_to(repo).parts[:-1])]
    tests = walk(repo, "*.bats", None, skip)
    if (
        len(scripts) == 1 and not tests and len(scripts[0].read_text(encoding="utf-8", errors="replace").splitlines()) < _SHELL_MIN_LINES
    ):  # lossy-ok: parse: the text is matched for a yes/no or one value, never stored or hashed
        return []
    return [p.relative_to(repo).as_posix() for p in (*scripts, *tests)]


_NODE_CODE_TOOLS = frozenset({"typescript", "vitest", "jest", "mocha", "ava", "tap", "@playwright/test"})
_NODE_TEST_SCRIPT = re.compile(r"\b(?:test|vitest|jest|mocha|tsc)\b")
# A manifest that runs or serves something is a service, not a tool (owner 2026-12-18, shelf-nbmm.112): a framework, a runtime
# dependency or a dev/start/serve script.
_NODE_FRAMEWORKS = frozenset(
    {"react", "vue", "svelte", "solid-js", "preact", "next", "nuxt", "astro", "vite", "express", "fastify", "koa", "hono", "@angular/core"}
)
_NODE_RUN_SCRIPTS = frozenset({"dev", "start", "serve", "preview"})


def _builds_tooling_only(manifest: Path) -> bool:
    """A package.json that only runs build tools: it has scripts, none tests or type-checks, no TypeScript or test runner is a dependency,
    and no tsconfig.json sits beside it. The code it serves is plain JS, tested by another stack's runner; the `node` profile (TypeScript,
    vitest) does not fit it. A manifest with no scripts is read as `node`, as before."""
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


# How many folders down a node manifest is looked for: bounded, since an unbounded walk reads vendored trees (shelf-nbmm.65).
NODE_MANIFEST_DEPTH = 6


def manifest_files(repo: Path, skip: tuple[str, ...]) -> dict[str, list[str]]:
    """Each stack present with the files that set it, from their manifests."""
    found: dict[str, list[str]] = {}
    if (folder := python_folder(repo, skip)) is not None:
        prefix = "" if folder == "." else f"{folder}/"
        locked = (repo / prefix / uv_tool.LOCK).is_file()
        found["python-uv" if locked else "python"] = [f"{prefix}pyproject.toml", *([f"{prefix}uv.lock"] if locked else [])]
    dotnet = [*walk(repo, "*.sln", 2, skip), *walk(repo, "*.slnx", 2, skip), *walk(repo, "*.csproj", 3, skip)]
    if dotnet:
        found["dotnet"] = [p.relative_to(repo).as_posix() for p in dotnet]
    if flakes := walk(repo, "flake.nix", 3, skip):
        found["nix"] = [p.relative_to(repo).as_posix() for p in flakes]
    if composes := [p for pattern in COMPOSE_FILES for p in walk(repo, pattern, 3, skip)]:
        found["compose"] = sorted(p.relative_to(repo).as_posix() for p in composes)
    if images := dockerfiles(repo, skip):
        found["dockerfile"] = [p.relative_to(repo).as_posix() for p in images]
    # go and rust are detected without a profile (0.18 dropped the profiles): the repo's code there is reported unjudged, never silent.
    for stack, manifest in (("node", "package.json"), ("go", "go.mod"), ("rust", "Cargo.toml")):
        # A node manifest may sit well below the root (apps/web, skill/x/ui: shelf-nbmm.65); walk() never enters dependency folders.
        if manifests := walk(repo, manifest, NODE_MANIFEST_DEPTH if stack == "node" else 2, skip):
            files = sorted((p.relative_to(repo).as_posix() for p in manifests), key=lambda rel: (rel.count("/"), rel))
            if stack != "node":
                found[stack] = files
                continue
            # Each manifest is judged on its own: a tooling file at the root must not hide the app below it (shelf-nbmm.112).
            tools = [f for f in files if _builds_tooling_only(repo / f)]
            if apps := [f for f in files if f not in tools]:
                found["node"] = apps
            if tools:
                found["node-tooling"] = tools
    if scripts := _shell_scripts(repo, skip):
        found["shell"] = scripts
    return found


def manifest_roots(found: dict[str, list[str]]) -> tuple[tuple[str, str], ...]:
    """The folder each code stack's first manifest sits in; a stack with no single manifest (dotnet, nix, ...) is rooted at the repo."""
    return tuple((s, str(Path(files[0]).parent)) for s, files in found.items() if s in {"node", "node-tooling", "python", "python-uv"})


def manifest_folders(found: dict[str, list[str]]) -> tuple[tuple[str, str], ...]:
    """Every distinct folder a code stack's manifests sit in, as (stack, folder), the shallowest first."""
    code = {"node", "node-tooling", "python", "python-uv"}
    return tuple((s, f) for s, files in found.items() if s in code for f in dict.fromkeys(str(Path(p).parent) for p in files))


def detect_stacks(repo: Path, skip: tuple[str, ...] = ()) -> tuple[str, ...]:
    """The stacks present, from their manifests."""
    return tuple(manifest_files(repo, skip))


def stack_file_list(repo: Path, stack: str, skip: tuple[str, ...] = ()) -> list[str]:
    """Every manifest file of `stack` (repo-relative), where `Profile.stack_files` only shows the first few."""
    return manifest_files(repo, skip).get(stack, [])


def detected_stack_roots(repo: Path) -> tuple[tuple[str, str], ...]:
    """The same manifest folders used by profile detection, for commands run in those stacks."""
    return manifest_roots(manifest_files(repo, ()))


def python_stack_folder(repo: Path) -> str:
    """The folder of the Python stack ("." at the root, `backend` below it; ADR 0034), as detection finds it."""
    roots = dict(detected_stack_roots(repo))
    return roots.get("python-uv") or roots.get("python") or "."
