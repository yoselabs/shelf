from __future__ import annotations

import tomllib
from typing import TYPE_CHECKING

from blueprint import escape_scan
from blueprint.parts_folder import FOLDER
from blueprint.stacks.node import node_gate
from blueprint.stacks.node.tools import floor_biome, floor_tsc

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    from blueprint.escape_scan import Key


def added(repo: Path, base: str) -> tuple[tuple[str, str], ...]:
    text = escape_scan.file_at(repo, base, f"{FOLDER}/step-inputs.toml")
    previous = tomllib.loads(text) if text is not None else {}
    return tuple(
        (tool, part.folder)
        for part in node_gate.plans(repo)
        for slot, tool in (("lint", floor_biome.NAME), ("types", floor_tsc.NAME))
        if (step := f"{part.module}::{slot}" if part.module else f"ui-{slot}") in part.steps and step not in previous
    )


def pending(repo: Path) -> bool:
    base = escape_scan.base_of(repo)
    return bool(base and added(repo, base))


def adopting(repo: Path, base: str) -> Callable[[Key], bool]:
    scopes = added(repo, base)
    existed: dict[str, bool] = {}

    def newly_checked(key: Key) -> bool:
        rule, file = key
        if not any(rule.startswith(f"{tool}:") and (folder == "." or file.startswith(f"{folder}/")) for tool, folder in scopes):
            return False
        if file not in existed:
            existed[file] = escape_scan.file_at(repo, base, file) is not None
        return existed[file]

    return newly_checked
