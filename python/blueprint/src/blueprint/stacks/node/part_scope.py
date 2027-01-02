from __future__ import annotations

from typing import TYPE_CHECKING

from blueprint.engine.ownership import Part
from blueprint.profile import load_state
from blueprint.stacks.node import discovery

if TYPE_CHECKING:
    from pathlib import Path


def configured_parts(repo: Path) -> tuple[Part, ...]:
    state = load_state(repo)
    declared = tuple(Part(module.path, module.stack, "") for module in state.modules if module.stack == "node")
    return discovery.parts(repo, state.skip, declared)


def part_at(repo: Path, folder: str) -> Part:
    return next((part for part in configured_parts(repo) if part.folder == folder), Part(folder, "node", ""))
