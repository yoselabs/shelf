from __future__ import annotations

import shlex
from pathlib import Path
from typing import TYPE_CHECKING

from blueprint import parts_folder, stack_seam
from blueprint.stacks.node import node_gate
from blueprint.tools import mise as mise_tool

if TYPE_CHECKING:
    from collections.abc import Sequence

PATH = f"{parts_folder.FOLDER}/workspace-init"
COMMAND = f"sh {PATH}"
HOOK_COMMAND = f'sh "$CLAUDE_PROJECT_DIR/{PATH}"'
_TEMPLATE = Path(__file__).resolve().parent / "data" / "workspace-init"


def wanted(repo: Path, uv_folder: str = ".") -> bool:
    names = (
        mise_tool.CONFIG,
        f".config/{mise_tool.CONFIG}",
        ".beads/config.yaml",
        *(stack.container_manifest for stack in stack_seam.LAYOUTS.values() if stack.container_manifest),
        f"{uv_folder}/pyproject.toml",
        f"{uv_folder}/uv.lock",
    )
    return any((repo / name).is_file() for name in names)


def render(uv_folder: str, node_folders: Sequence[str] = (), *, node_inputs: dict[str, tuple[str, ...]] | None = None) -> str:
    folders = " ".join(shlex.quote(f) for f in node_folders)
    text = _TEMPLATE.read_text(encoding="utf-8").replace("@UV_FOLDER@", uv_folder)
    function = node_gate.install_function() if folders else ""
    text = text.replace("@NODE_FOLDERS@", folders).replace("@NODE_INSTALL_FUNCTION@", function)
    return node_gate.workspace_install(text, node_inputs or {})
