from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from blueprint.concerns.stacks.profile_data import load_profiles
from blueprint.model import SKIP_DIRS, Context, Finding, FixedBy, check, failing, not_applicable, passing
from blueprint.profile import load_state
from blueprint.projects import discover, python_members
from blueprint.tools import biome as biome_tool
from blueprint.tools import knip as knip_tool
from blueprint.tools import node_commands as node_tool
from blueprint.tools import ruff as ruff_tool
from blueprint.tools import typescript as typescript_tool
from blueprint.tools import uv as uv_tool
from blueprint.tools.pyrefly import FILE as PYREFLY_FILE

if TYPE_CHECKING:
    from blueprint.model import Profile

_ID = "layout.stacks-in-own-folders"
_STATEMENT = (
    "one code base is the repo root; several live in python/ and typescript/ for libraries, backend/ and frontend/ for apps (ADR 0034)"
)
_NODE = frozenset({node_tool.LANGUAGE})
_TOOLS = frozenset({"node-tooling"})
_REPO_LEVEL = frozenset(
    {"docs", "deploy", "packaging", "contract", "scripts", "tools", "backend", "frontend", "packages", uv_tool.LANGUAGE, node_tool.FOLDER}
)
_PYTHON_FILES = (uv_tool.PROJECT, uv_tool.LOCK, ".python-version", PYREFLY_FILE, ruff_tool.PLAIN)
_NODE_FILES = (
    node_tool.PROJECT,
    "package-lock.json",
    "pnpm-lock.yaml",
    node_tool.WORKSPACE,
    "yarn.lock",
    typescript_tool.TSCONFIG,
    biome_tool.JSON,
    knip_tool.JSON,
)
_NODE_SUFFIXES = (".js", ".mjs", ".cjs", ".ts", ".tsx", ".css", ".html")
_CODE_SUFFIX = {"backend": (".py", ".cs", ".go", ".rs"), "frontend": (".js", ".mjs", ".cjs", ".ts", ".tsx", ".html")}


def _nested(folder: str) -> bool:
    parts = Path(folder).parts if folder != "." else ()
    return len(parts) > 1 or any(p.startswith(".") for p in parts)


def code_bases(profile: Profile) -> list[tuple[str, str]]:
    profiles = load_profiles()
    folders = [(s, f) for s, f in profile.stack_folders if s in profile.stacks]
    folders += [(s, ".") for s in profile.stacks if s not in {stack for stack, _ in folders}]
    return [
        (s, f)
        for s, f in folders
        if s not in _TOOLS
        and not _nested(f)
        and (s not in profiles or profiles[s].family == "language")
        and s not in {"nix", "shell", "compose", "dockerfile"}
    ]


def _wanted(stack: str, kind: str) -> str:
    if kind == "library":
        return node_tool.FOLDER if stack in _NODE else uv_tool.LANGUAGE
    return "frontend" if stack in _NODE else "backend"


def _has_source(folder: Path, suffixes: tuple[str, ...], depth: int) -> bool:
    entries = sorted(folder.iterdir())
    if any(e.is_file() and e.name.endswith(suffixes) for e in entries):
        return True
    return depth > 1 and any(e.is_dir() and e.name not in SKIP_DIRS and _has_source(e, suffixes, depth - 1) for e in entries)


def _source_folders(repo: Path, suffixes: tuple[str, ...], skip: set[str]) -> list[str]:
    return [
        entry.name
        for entry in sorted(repo.iterdir())
        if entry.is_dir()
        and not entry.name.startswith(".")
        and entry.name not in SKIP_DIRS | _REPO_LEVEL | skip
        and _has_source(entry, suffixes, 3)
    ]


def _root_move(ctx: Context, stack: str, taken: set[str]) -> str:
    target = _wanted(stack, ctx.profile.kind)
    node = stack in _NODE
    files = _NODE_FILES if node else _PYTHON_FILES
    names = [f for f in files if (ctx.repo / f).is_file()]
    if node:
        names += sorted(p.name for p in ctx.repo.iterdir() if p.is_file() and p.name.endswith(_NODE_SUFFIXES) and p.name not in names)
    members = (
        {
            project.folder: project.folder
            for project in discover(ctx.repo, ctx.profile.ignore)
            if project.workspace == "." and node_tool.LANGUAGE in project.languages
        }
        if node
        else python_members(ctx.repo)
    )
    names += sorted(members.values())
    names += _source_folders(ctx.repo, _CODE_SUFFIX["frontend" if node else "backend"], taken | set(members.values()))
    return f"git mv {' '.join(names)} {target}/"


def _fix_for(ctx: Context, stack: str, folder: str, taken: set[str], bases: list[tuple[str, str]]) -> str:
    target = _wanted(stack, ctx.profile.kind)
    if (stack, target) in bases:
        return f"make {folder}/ a package of the {target}/ workspace (a stack has one folder, ADR 0034)"
    return f"git mv {folder} {target}" if folder != "." else _root_move(ctx, stack, taken)


def judge(ctx: Context) -> Finding:
    bases = code_bases(ctx.profile)
    if not bases:
        return not_applicable("no code base detected: there is no layout to judge")
    if len(bases) == 1:
        stack, folder = bases[0]
        if folder != ".":
            return failing(
                f"one code base ({stack}) in {folder}/: with one stack the repo root is the service, a folder is a layer for nothing",
                f"move {folder}/'s contents to the repo root (`git mv {folder}/<each> .`), then `uv run blueprint gate render` and fix "
                f"each path the move breaks; two code bases would each live in {_wanted(uv_tool.LANGUAGE, ctx.profile.kind)}/ "
                f"and {_wanted(node_tool.LANGUAGE, ctx.profile.kind)}/",
                FixedBy.OWNER,
            )
        return passing(f"one code base ({stack}), at {'the repo root' if folder == '.' else folder + '/'}")
    if len({_wanted(s, ctx.profile.kind) for s, _ in bases}) == 1 and any(f == "." for _, f in bases):
        return passing(f"one stack ({bases[0][0]}) with its root service and {len(bases) - 1} more package(s) in folders")
    misplaced = [(s, f) for s, f in bases if f != _wanted(s, ctx.profile.kind)]
    if not misplaced:
        return passing("; ".join(f"{s} in {f}/" for s, f in bases))
    taken = {f for _, f in bases if f != "."} | set(load_state(ctx.repo).shared)
    notes = [f"{s} {'at the repo root' if f == '.' else f'in {f}/'}, not {_wanted(s, ctx.profile.kind)}/" for s, f in misplaced]
    moves = [_fix_for(ctx, s, f, taken, bases) for s, f in misplaced]
    return failing(
        f"{len(bases)} code bases ({', '.join(s for s, _ in bases)}) and " + "; ".join(notes),
        "; ".join(moves) + ". Then `uv run blueprint gate render` and fix each path the move breaks; the root keeps the justfile, "
        "AGENTS.md, mise.toml, .config/blueprint, docs and deploy files",
        FixedBy.OWNER,
    )


check("layout.stacks-in-own-folders", _STATEMENT, layer="stack")(judge)
