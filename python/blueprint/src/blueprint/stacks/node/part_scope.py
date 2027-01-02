from __future__ import annotations

import tomllib
from typing import TYPE_CHECKING

from blueprint import config
from blueprint.engine import ownership
from blueprint.engine.ownership import Part
from blueprint.model_walk import as_tables
from blueprint.profile import load_state
from blueprint.stacks.node import discovery

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path


def configured_parts(repo: Path) -> tuple[Part, ...]:
    state = load_state(repo)
    declared = tuple(Part(module.path, module.stack, "") for module in state.modules if module.stack == "node")
    return discovery.parts(repo, state.skip, declared)


def part_at(repo: Path, folder: str) -> Part:
    return next((part for part in configured_parts(repo) if part.folder == folder), Part(folder, "node", ""))


def parts_from(names: tuple[str, ...], read: Callable[[str], str | None]) -> tuple[Part, ...]:
    state = tomllib.loads(read(config.STATE_FILE) or "")
    declared = tuple(
        Part(str(module.get("path", ".")), "node", "") for module in as_tables(state.get("module")) if module.get("stack") == "node"
    )
    return ownership.parts_from(names, read, (discovery.PROJECT_FILE,), discovery.workspace_from, declared)


def packaged(repo: Path, part: Part) -> bool:
    folder = repo / part.folder
    return any((parent / "package.json").is_file() for parent in (folder, *folder.parents) if parent.is_relative_to(repo))


def coverage_parts(repo: Path) -> tuple[Part, ...]:
    return tuple(part for part in configured_parts(repo) if packaged(repo, part))
