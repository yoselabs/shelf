"""`blueprint gate js-lint`: Biome over the JavaScript and TypeScript that no node module's own recipes read (shelf-qoh5.2).

The one node module the gate renders recipes for lints its own folder under its `biome.json`. Every other file (a loose script, a
folder with no lockfile, a second node module) is named to Biome under the settings below, so none waits for a project file.
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import TYPE_CHECKING

from blueprint import code_files, gate_py, node_gate
from blueprint.tools import biome as biome_tool

if TYPE_CHECKING:
    from blueprint.listing import FileListing

_TIMEOUT = 3600.0
SETTINGS = {
    "formatter": {"indentStyle": "space", "indentWidth": 2, "lineWidth": 140},
    "linter": {"enabled": True},  # Biome's recommended rules are its default
}


def loose(repo: Path, known: FileListing | None = None) -> list[str] | None:
    """The files no rendered node recipe lints; None when git cannot list them."""
    files = code_files.listed(repo, code_files.NODE, known)
    if not files:
        return files
    plan = node_gate.plan(repo)
    if plan is None or not any((repo / plan.folder / name).is_file() for name in biome_tool.FILES):
        return files
    return [] if plan.folder == "." else [f for f in files if not f.startswith(f"{plan.folder}/")]


def js_lint(repo: Path, *, whole: bool) -> int:
    """Biome's exit code over the selected files; 2 when they cannot be listed or the tool is not there."""
    files = loose(repo)
    if files is None:
        sys.stderr.write("js-lint: git cannot list the files of this repository\n")
        return 2
    if not whole and (picked := gate_py.changed(repo, ["*"], (), scope="changed")) is not None:
        files = [f for f in files if f in set(picked)]
    if not files:
        sys.stdout.write("skipped js-lint: no JavaScript file changed\n")
        return 0
    sys.stdout.write(f"gate-note: {len(files)} files\n")
    sys.stdout.flush()
    with tempfile.TemporaryDirectory() as folder:
        (Path(folder) / biome_tool.JSON).write_text(json.dumps(SETTINGS), encoding="utf-8")
        cmd = [biome_tool.NAME, *biome_tool.CI.split()[1:], f"--config-path={folder}", *files]
        try:
            return subprocess.run(cmd, cwd=repo, check=False, timeout=_TIMEOUT).returncode
        except FileNotFoundError:
            sys.stderr.write("js-lint: biome is not installed -- run just tools\n")
            return 2
