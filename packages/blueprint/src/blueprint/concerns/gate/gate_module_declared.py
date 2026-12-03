"""Gate module-declared: a repo states its code folders as `[[module]]` in .config/blueprint.toml (shelf-zc4m.6).

A module is named by its folder, never by its stack or framework. Render reads the declaration over detection; this row judges it:
a detected stack folder below the root nobody declared, a declared folder that is missing, a declared module with no `<folder>/mod.just`
(the repo's own file, where an agent's custom recipes go), a name that is the stack or a framework rather than the folder.
"""

from __future__ import annotations

import posixpath
from typing import TYPE_CHECKING

from blueprint import node_gate
from blueprint.model import Context, Finding, FixedBy, failing, not_applicable, passing
from blueprint.profile import Module, detected_stack_roots, load_state

if TYPE_CHECKING:
    from pathlib import Path

_STACK_OF = {"node": "node", "python": "python", "python-uv": "python"}


def module_declared(ctx: Context) -> Finding:
    """Every code folder below the root is a declared module, and every declared module has its folder, its mod.just and its own name."""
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
    if twin := _same_name(declared):
        return failing(twin, "rename one folder: modules are named by their folder, and two `mod <name>` would share one body file")
    for module in declared:
        if problem := _problem(ctx, module):
            return failing(*problem)
    return passing(f"{len(declared)} declared module(s), each with its folder and mod.just: {', '.join(m.path for m in declared)}")


def mod_just_text(repo: Path, folder: str) -> str:
    """The text of `<folder>/mod.just` without its comment lines, or empty when there is none."""
    path = repo / node_gate.module_justfile(folder)
    return "\n".join(line for line in path.read_text().splitlines() if not line.lstrip().startswith("#")) if path.is_file() else ""


def _same_name(declared: tuple[Module, ...] | list[Module]) -> str | None:
    """Evidence when two declared modules have one folder name (`web/ui`, `admin/ui`): both would be `mod ui` with one body file."""
    by_name: dict[str, list[str]] = {}
    for module in declared:
        if module.path != ".":
            by_name.setdefault(posixpath.basename(module.path), []).append(module.path)
    twins = {name: folders for name, folders in by_name.items() if len(folders) > 1}
    return "; ".join(f"{' and '.join(folders)} have the same module name {name!r}" for name, folders in sorted(twins.items())) or None


def _problem(ctx: Context, module: Module) -> tuple[str, str] | None:
    """`(evidence, remediation)` of the first thing wrong with one declared module, or None."""
    folder = module.path
    own = posixpath.basename(folder)
    if module.name and module.name != own:
        what = "its stack" if module.name == module.stack else "a framework" if module.name in module.frameworks else "not its folder"
        return (
            f"module {folder!r} is named {module.name!r}, {what}: a module is named by its folder ({own!r})",
            f"delete `name = {module.name!r}` from the [[module]] of {folder}, or rename the folder",
        )
    if not (ctx.repo / folder).is_dir():
        return f"module {folder!r} is declared but the folder does not exist", f"create the folder {folder}, or delete its [[module]]"
    if folder == ".":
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
