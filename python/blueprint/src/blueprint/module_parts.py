from __future__ import annotations

import os
from enum import Enum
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


class Made(Enum):
    CREATED = "created"
    KEPT = "kept"


def create_once(path: Path, text: str) -> Made:
    try:
        handle = path.open("x", encoding="utf-8")
    except FileExistsError:
        return Made.KEPT
    with handle:
        handle.write(text)
    return Made.CREATED


def _planned_modules(repo: Path) -> list[str]:
    return [plan.folder for plan in node_gate.plans(repo) if plan.module]


def _composed(repo: Path) -> dict[str, str]:
    taken = {".", *_planned_modules(repo)}
    return {m.path: composed for m in load_state(repo).modules if m.path not in taken and (composed := snippets.text(repo, m))}


def standalone(repo: Path) -> dict[str, str]:
    found = _composed(repo)
    out = {
        module_paths.module_body_path(folder): _BODY_HEADER.format(name=module_paths.module_name(folder), folder=folder)
        + "\n"
        + composed
        + "\n"
        for folder, composed in found.items()
    }
    if found:
        lines = "".join(
            f"mod {module_paths.module_name(folder)} '{os.path.relpath(module_paths.module_justfile(folder), FOLDER)}'\n"
            for folder in sorted(found)
        )
        out[snippets.PART] = (
            "# Rendered by `blueprint gate render` -- never edit. Declares the just modules composed from plugin snippets.\n"
            "# The path is explicit: a bare `mod x` in an imported file resolves next to that file.\n" + lines
        )
    return out


def own_folders(repo: Path) -> list[str]:
    return [*_planned_modules(repo), *sorted(_composed(repo))]
