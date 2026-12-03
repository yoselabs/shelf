"""Per-plugin `.just` snippets, composed per module folder (shelf-zc4m.7).

A plugin ships `snippets/<name>.just` and names it in its manifest: `[[snippet]]` with `name`, `stack` and optional `frameworks`.
A snippet joins every declared `[[module]]` that has its stack (the declared one, or a manifest of it in the folder: `package.json` is
node, `pyproject.toml` is python) and declares all its frameworks. The module's body, `.config/blueprint/modules/<folder>.just`, is the
stack's own recipes (node: the tools its configs name) followed by the snippets in `(plugin, name)` order: the same repo gives the same
bytes. The root justfile calls a snippet recipe as `<folder>::<recipe>`, ad hoc; `<folder>/mod.just` is the repo's own file for its custom
recipes (`gate.module-snippets` fails one that redefines a snippet's recipe).
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

from blueprint import plugins
from blueprint.parts_folder import FOLDER
from blueprint.profile import Module, load_state

if TYPE_CHECKING:
    from pathlib import Path

    from blueprint.plugins import Snippet

PLUGIN_DIR = plugins.PLUGIN_DIR
PART = f"{FOLDER}/snippets.just"
_MANIFEST_STACKS = {"package.json": "node", "pyproject.toml": "python"}
_RECIPE = re.compile(r"(?m)^(?:@)?([A-Za-z_][\w-]*)(?:\s+[^\n:=]*)?:(?!=)")


def asked(directory: Path | None = None, switches: tuple[tuple[str, bool], ...] = ()) -> list[Snippet]:
    """Every snippet of a plugin the repo asks, in `(plugin, name)` order."""
    found = plugins.load_plugins(directory or PLUGIN_DIR)
    off = plugins.resolve(switches, found)
    return sorted((s for p in found.values() if p.id not in off for s in p.snippets), key=lambda s: (s.plugin, s.name))


def stacks_of(repo: Path, module: Module) -> set[str]:
    """The stacks a module has: its declared one and every manifest of one in its folder."""
    return {module.stack} | {stack for name, stack in _MANIFEST_STACKS.items() if (repo / module.path / name).is_file()}


def applicable(repo: Path, module: Module) -> list[Snippet]:
    """The snippets composed into `module`."""
    stacks = stacks_of(repo, module)
    return [s for s in asked(PLUGIN_DIR, load_state(repo).plugins) if s.stack in stacks and set(s.frameworks) <= set(module.frameworks)]


def body(snippet: Snippet) -> str:
    return (PLUGIN_DIR / "snippets" / f"{snippet.name}.just").read_text(encoding="utf-8").rstrip("\n")


def recipes(text: str) -> list[str]:
    """The recipe names a just text defines (the `[private]` ones too; a variable assignment `x := ...` is none)."""
    return _RECIPE.findall(text)


def text(repo: Path, module: Module) -> str:
    """The composed snippets of `module`, one block each, with a comment naming its plugin; empty when none applies."""
    return "\n\n".join(f"# snippet `{s.name}` of plugin `{s.plugin}`\n{body(s)}" for s in applicable(repo, module))


def mismatched(repo: Path, module: Module) -> list[Snippet]:
    """Snippets that name every framework the module declares but a stack it does not have: asked for, never composed."""
    stacks = stacks_of(repo, module)
    return [
        s
        for s in asked(PLUGIN_DIR, load_state(repo).plugins)
        if s.stack not in stacks and s.frameworks and set(s.frameworks) <= set(module.frameworks)
    ]
