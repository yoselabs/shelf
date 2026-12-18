"""The just modules of a repo that the node stack does not render: a declared `[[module]]` that has snippets (shelf-zc4m.7).

The node stack renders its own folder's module (`node_gate.plan`, snippets appended). Any other declared module whose snippets apply gets
the body `.config/blueprint/modules/<folder>.just` and a `mod` line in `.config/blueprint/snippets.just`; `<folder>/mod.just` is the
repo's own file, created once.
"""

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
    """What `create_once` found: it wrote the file, or the repo's own file was already there."""

    CREATED = "created"
    KEPT = "kept"


def create_once(path: Path, text: str) -> Made:
    """Write `text` to `path` only if nothing is there (exclusive create, so no check precedes the write)."""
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
    """`{folder: composed snippets}` of the declared modules with snippets that the node stack does not render."""
    taken = _node_folder(repo)
    return {m.path: composed for m in load_state(repo).modules if m.path not in {".", taken} and (composed := snippets.text(repo, m))}


def standalone(repo: Path) -> dict[str, str]:
    """`{part path: text}` of the modules with snippets that the node stack does not render."""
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
    """The folders whose `<folder>/mod.just` the render creates once: the node module and every standalone one."""
    node = _node_folder(repo)
    return [*([node] if node else []), *sorted(_composed(repo))]
