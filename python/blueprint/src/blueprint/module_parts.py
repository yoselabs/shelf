from __future__ import annotations

import os
from enum import Enum
from typing import TYPE_CHECKING

from blueprint import node_gate, snippets
from blueprint.parts_folder import FOLDER
from blueprint.profile import load_state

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


def _node_folder(repo: Path) -> str | None:
    plan = node_gate.plan(repo)
    return plan.folder if plan and plan.module else None


def _composed(repo: Path) -> dict[str, str]:
    taken = _node_folder(repo)
    return {m.path: composed for m in load_state(repo).modules if m.path not in {".", taken} and (composed := snippets.text(repo, m))}


def standalone(repo: Path) -> dict[str, str]:
    found = _composed(repo)
    out = {
        node_gate.module_body_path(folder): _BODY_HEADER.format(name=node_gate.module_name(folder), folder=folder) + "\n" + composed + "\n"
        for folder, composed in found.items()
    }
    if found:
        lines = "".join(
            f"mod {node_gate.module_name(folder)} '{os.path.relpath(node_gate.module_justfile(folder), FOLDER)}'\n"
            for folder in sorted(found)
        )
        out[snippets.PART] = (
            "# Rendered by `blueprint gate render` -- never edit. Declares the just modules composed from plugin snippets.\n"
            "# The path is explicit: a bare `mod x` in an imported file resolves next to that file.\n" + lines
        )
    return out


def own_folders(repo: Path) -> list[str]:
    node = _node_folder(repo)
    return [*([node] if node else []), *sorted(_composed(repo))]
