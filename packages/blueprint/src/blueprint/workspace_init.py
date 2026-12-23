"""The workspace init script a repo carries: one idempotent command that makes a fresh clone or worktree ready for `just check`.

Variant decision (shelf-nbmm.104), recorded here because the reasons outlive the bead:

- Rendered SessionStart hook running a plain sh script, keyed on a checksum marker of the lock files: chosen. Until mise trusts
  the config every mise shim refuses, uv and just included, so nothing the gate itself runs can run first; only a script that
  needs no shim can repair that. The marker makes the common session cost one `cksum`.
- Just prelude (a `check` dependency): rejected. `just` is a shim too, so it dies before the prelude runs; and it would pay the
  check on every recipe instead of once per session.
- Trust: the script never runs `mise trust` itself (the config can run code, the owner's yes; mise already trusts the same path in
  a linked worktree of a trusted checkout). Untrusted gives a diagnosis and exit 3 before any change.
- One command shared with delegate workers and the cold-clone audit row: `sh .config/blueprint/workspace-init`.

Generic: each stage runs only when the repo's own files call for it (mise config, uv.lock, a node folder's lockfile, .beads, prek
config).
"""

from __future__ import annotations

import shlex
from pathlib import Path
from typing import TYPE_CHECKING

from blueprint import node_gate, parts_folder
from blueprint.tools import mise as mise_tool

if TYPE_CHECKING:
    from collections.abc import Sequence

PATH = f"{parts_folder.FOLDER}/workspace-init"
COMMAND = f"sh {PATH}"
HOOK_COMMAND = f'sh "$CLAUDE_PROJECT_DIR/{PATH}"'
_TEMPLATE = Path(__file__).resolve().parent / "data" / "workspace-init"


def wanted(repo: Path, uv_folder: str = ".") -> bool:
    """Whether the repo has something to initialise: a mise config, a beads database or a uv project (a plan that adds a mise config
    renders the same script it rendered before, so an apply converges in one pass)."""
    names = (mise_tool.CONFIG, f".config/{mise_tool.CONFIG}", ".beads/config.yaml", f"{uv_folder}/pyproject.toml", f"{uv_folder}/uv.lock")
    return any((repo / name).is_file() for name in names)


def render(uv_folder: str, node_folders: Sequence[str] = ()) -> str:
    """The script, with the folder of the stack's lock file filled in (`.` at the root) and the declared node folders, each given the
    frozen install the gate's own install recipe runs."""
    folders = " ".join(shlex.quote(f) for f in node_folders)
    text = _TEMPLATE.read_text(encoding="utf-8").replace("@UV_FOLDER@", uv_folder)
    function = node_gate.install_function() if folders else ""
    return text.replace("@NODE_FOLDERS@", folders).replace("@NODE_INSTALL_FUNCTION@", function)
