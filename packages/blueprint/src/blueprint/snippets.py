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
    found = plugins.load_plugins(directory or PLUGIN_DIR)
    off = plugins.resolve(switches, found)
    return sorted((s for p in found.values() if p.id not in off for s in p.snippets), key=lambda s: (s.plugin, s.name))


def stacks_of(repo: Path, module: Module) -> set[str]:
    return {module.stack} | {stack for name, stack in _MANIFEST_STACKS.items() if (repo / module.path / name).is_file()}


def applicable(repo: Path, module: Module) -> list[Snippet]:
    stacks = stacks_of(repo, module)
    return [s for s in asked(PLUGIN_DIR, load_state(repo).plugins) if s.stack in stacks and set(s.frameworks) <= set(module.frameworks)]


def body(snippet: Snippet) -> str:
    return (PLUGIN_DIR / "snippets" / f"{snippet.name}.just").read_text(encoding="utf-8").rstrip("\n")


def recipes(text: str) -> list[str]:
    return _RECIPE.findall(text)


def text(repo: Path, module: Module) -> str:
    return "\n\n".join(f"# snippet `{s.name}` of plugin `{s.plugin}`\n{body(s)}" for s in applicable(repo, module))


def mismatched(repo: Path, module: Module) -> list[Snippet]:
    stacks = stacks_of(repo, module)
    return [
        s
        for s in asked(PLUGIN_DIR, load_state(repo).plugins)
        if s.stack not in stacks and s.frameworks and set(s.frameworks) <= set(module.frameworks)
    ]
