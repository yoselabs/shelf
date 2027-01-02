from __future__ import annotations

from typing import TYPE_CHECKING

from blueprint import code_files, module_paths, projects
from blueprint.model import Context, Finding, FixedBy, failing, not_applicable, passing
from blueprint.profile import Module, detected_stack_roots, load_state
from blueprint.stacks.node import node_build_outputs

if TYPE_CHECKING:
    from pathlib import Path

_STACK_OF = {"node": "node", "python": "python", "python-uv": "python"}


def module_declared(ctx: Context) -> Finding:
    declared = load_state(ctx.repo).modules
    builds = node_build_outputs.declarations(ctx.repo)
    detected = sorted((_STACK_OF[s], f) for s, f in detected_stack_roots(ctx.repo) if s in _STACK_OF and f != ".")
    if not declared and not detected and not builds:
        return not_applicable("no code folder below the repo root and no [[module]]")
    missing = [(stack, folder) for stack, folder in detected if stack != code_files.NODE and folder not in {m.path for m in declared}]
    if missing:
        tables = "".join(f'\n[[module]]\npath = "{folder}"\nstack = "{stack}"\n' for stack, folder in missing)
        return failing(
            f"{', '.join(f for _, f in missing)} holds code but no [[module]] declares it",
            f"add to .config/blueprint.toml:{tables}",
        )
    for module in (*declared, *builds):
        if problem := _problem(ctx, module):
            return failing(*problem)
    return passing(f"{len(declared)} declared module(s), each in order: {', '.join(m.path for m in declared)}")


def mod_just_text(repo: Path, folder: str) -> str:
    path = repo / module_paths.module_justfile(folder)
    return "\n".join(line for line in path.read_text().splitlines() if not line.lstrip().startswith("#")) if path.is_file() else ""


def _problem(ctx: Context, module: Module) -> tuple[str, str] | None:
    folder = module.path
    if reason := node_build_outputs.problem(ctx.repo, module):
        return (
            f"module {folder!r} build {module.build!r} {reason}",
            "remove the build claim or declare a separate generated output with a rendered build-check step",
        )
    if not (ctx.repo / folder).is_dir():
        return f"module {folder!r} is declared but the folder does not exist", f"create the folder {folder}, or delete its [[module]]"
    node_project = module.stack == code_files.NODE and (ctx.repo / folder / dict(projects.MANIFESTS)[module.stack]).is_file()
    if folder == "." or not (
        node_project or (ctx.repo / module_paths.module_body_path(folder, module_paths.resolved(ctx.repo).get(folder, ""))).is_file()
    ):
        return None
    mod_just = module_paths.module_justfile(folder)
    if not (ctx.repo / mod_just).is_file():
        fix = (
            "run `uv run blueprint gate render`: it creates the file once"
            if module.stack == "node"
            else f"create {mod_just}: the repo's own recipes for the folder (it may be empty)"
        )
        return f"module {folder!r} has no {mod_just}", fix
    return None


__all__ = ["FixedBy", "module_declared"]
