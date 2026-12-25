"""Gate module-declared: a repo states its code folders as `[[module]]` in .config/blueprint.toml (shelf-zc4m.6).

A module is named by its folder, never by its stack or framework (the loader refuses a `name`).
Render reads the declaration over detection; this row judges it:
a detected stack folder below the root nobody declared, a declared folder that is missing, a module that renders recipes with no
`<folder>/mod.just` (the repo's own file, where an agent's custom recipes go).
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from blueprint import module_parts, node_gate
from blueprint.model import Context, Finding, FixedBy, failing, not_applicable, passing
from blueprint.profile import Module, detected_stack_roots, load_state

if TYPE_CHECKING:
    from pathlib import Path

_STACK_OF = {"node": "node", "python": "python", "python-uv": "python"}


def module_declared(ctx: Context) -> Finding:
    """Every code folder below the root is a declared module; each has its folder, and its mod.just when it renders recipes."""
    declared = load_state(ctx.repo).modules
    detected = sorted((_STACK_OF[s], f) for s, f in detected_stack_roots(ctx.repo) if s in _STACK_OF and f != ".")
    if not declared and not detected:
        return not_applicable("no code folder below the repo root and no [[module]]")
    missing = [(stack, folder) for stack, folder in detected if folder not in {m.path for m in declared}]
    if missing:
        tables = "".join(f'\n[[module]]\npath = "{folder}"\nstack = "{stack}"\n' for stack, folder in missing)
        return failing(
            f"{', '.join(f for _, f in missing)} holds code but no [[module]] declares it",
            f"add to .config/blueprint.toml:{tables}",
        )
    renders = set(module_parts.own_folders(ctx.repo))
    for module in declared:
        if problem := _problem(ctx, module, renders=module.path in renders):
            return failing(*problem)
    return passing(f"{len(declared)} declared module(s), each in order: {', '.join(m.path for m in declared)}")


def mod_just_text(repo: Path, folder: str) -> str:
    """The text of `<folder>/mod.just` without its comment lines, or empty when there is none."""
    path = repo / node_gate.module_justfile(folder)
    return "\n".join(line for line in path.read_text().splitlines() if not line.lstrip().startswith("#")) if path.is_file() else ""


def _problem(ctx: Context, module: Module, *, renders: bool) -> tuple[str, str] | None:
    """`(evidence, remediation)` of the first thing wrong with one declared module, or None."""
    folder = module.path
    if not (ctx.repo / folder).is_dir():
        return f"module {folder!r} is declared but the folder does not exist", f"create the folder {folder}, or delete its [[module]]"
    if folder == "." or not renders:
        return None
    mod_just = node_gate.module_justfile(folder)
    if not (ctx.repo / mod_just).is_file():
        fix = (
            "run `uv run blueprint gate render`: it creates the file once"
            if module.stack == "node"
            else f"create {mod_just}: the repo's own recipes for the folder (it may be empty)"
        )
        return f"module {folder!r} has no {mod_just}", fix
    return None


__all__ = ["FixedBy", "module_declared"]
