from __future__ import annotations

import os
import re
from typing import TYPE_CHECKING

from blueprint import module_paths, snippets
from blueprint.parts_folder import FOLDER
from blueprint.profile import load_state
from blueprint.stacks.node import node_gate

if TYPE_CHECKING:
    from pathlib import Path

_BODY_HEADER = (
    "# Rendered by `blueprint gate render` -- never edit. The body of the `{name}` module: `{folder}/mod.just` imports it and holds the\n"
    "# repo's own recipes for the folder. Each block below is a snippet of a plugin; call a recipe as `{name}::<recipe>`.\n"
)


def module_text(repo: Path, folder: str, name: str) -> str:
    path = repo / module_paths.module_justfile(folder)
    text = path.read_text() if path.is_file() else ""
    wanted = module_paths.module_import(folder, name)
    imports = re.compile(r"(?m)^import\s+['\"]([^'\"]+)['\"]")
    held = [match for match in imports.finditer(text) if (path.parent / match[1]).resolve().parent == (repo / FOLDER / "modules").resolve()]
    for match in reversed(held):
        text = text[: match.start()] + wanted + text[match.end() :]
    return text if held else f"{wanted}\n{text}"


def _planned_modules(repo: Path) -> list[str]:
    return [plan.folder for plan in node_gate.plans(repo) if plan.module]


def _composed(repo: Path) -> dict[str, str]:
    taken = {".", *_planned_modules(repo)}
    return {m.path: composed for m in load_state(repo).modules if m.path not in taken and (composed := snippets.text(repo, m))}


def standalone(repo: Path) -> dict[str, str]:
    found = _composed(repo)
    chosen = module_paths.resolved(repo)
    out = {
        module_paths.module_body_path(folder, chosen[folder]): _BODY_HEADER.format(name=chosen[folder], folder=folder)
        + "\n"
        + composed
        + "\n"
        for folder, composed in found.items()
    }
    if found:
        lines = "".join(
            f"mod {chosen[folder]} '{os.path.relpath(module_paths.module_justfile(folder), FOLDER)}'\n" for folder in sorted(found)
        )
        out[snippets.PART] = (
            "# Rendered by `blueprint gate render` -- never edit. Declares the just modules composed from plugin snippets.\n"
            "# The path is explicit: a bare `mod x` in an imported file resolves next to that file.\n" + lines
        )
    return out


def own_folders(repo: Path) -> list[str]:
    return [*_planned_modules(repo), *sorted(_composed(repo))]


def write_modules(repo: Path) -> list[str]:
    changed = []
    names = module_paths.resolved(repo)
    for folder in own_folders(repo):
        name = module_paths.module_justfile(folder)
        text = module_text(repo, folder, names[folder])
        path = repo / name
        try:
            current = path.read_text()
        except FileNotFoundError:
            current = None
        if current != text:
            path.write_text(text)
            changed.append(name)
    return changed
