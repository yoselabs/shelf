from __future__ import annotations

from typing import TYPE_CHECKING

from blueprint import config
from blueprint.profile import load_state

if TYPE_CHECKING:
    from pathlib import Path


def claims(repo: Path) -> dict[str, str]:
    found = {module.path: module.build for module in load_state(repo).modules if module.stack == "node" and module.build}
    for entry in config.tool(repo)[0].gate.generated:
        if not entry.project or entry.command:
            continue
        if len(entry.outputs) != 1:
            message = f"generated {entry.name}: a project build claim needs exactly one output folder"
            raise ValueError(message)
        output = entry.outputs[0]
        if entry.project in found and found[entry.project] != output:
            message = f"generated {entry.name}: conflicting build outputs for {entry.project}"
            raise ValueError(message)
        found[entry.project] = output
    return found
