from __future__ import annotations

import sys
import tempfile
from pathlib import Path
from typing import TYPE_CHECKING

from blueprint import code_files, config, findings, gate_py, node_gate, node_lint, parts_folder
from blueprint.floor import javascript
from blueprint.tools import biome as biome_tool
from blueprint.tools import floor_biome, floor_tsc

if TYPE_CHECKING:
    from blueprint.listing import FileListing


_CONFIGS = (
    findings.RECORD,
    config.STATE_FILE,
    *(f"{parts_folder.FOLDER}/{name}" for name in (floor_biome.BASE, floor_tsc.BASE)),
    *floor_biome.CONFIGS,
    floor_biome.PACKAGES,
)


def loose(repo: Path, known: FileListing | None = None) -> list[str] | None:
    files = code_files.listed(repo, code_files.NODE, known)
    if not files:
        return files
    plan = node_gate.plan(repo)
    if plan is None or not any((repo / plan.folder / name).is_file() for name in biome_tool.FILES):
        return files
    return [] if plan.folder == "." else [f for f in files if not f.startswith(f"{plan.folder}/")]


def js_lint(repo: Path, *, whole: bool) -> int:
    files = loose(repo)
    if files is None:
        sys.stderr.write("js-lint: git cannot list the files of this repository\n")
        return 2
    if not whole and (picked := gate_py.changed(repo, ["*"], _CONFIGS, scope="changed")) is not None:
        files = [f for f in files if f in set(picked)]
    if not files:
        sys.stdout.write("skipped js-lint: no JavaScript file changed\n")
        return 0
    sys.stdout.write(f"gate-note: {len(files)} files\n")
    sys.stdout.flush()
    code = node_lint.floor_and_comments(repo, files)
    return max(code, findings.judge(repo, lint_loose(repo, files), files))


def lint_loose(repo: Path, files: list[str]) -> findings.Found:
    with tempfile.TemporaryDirectory() as folder:
        (Path(folder) / biome_tool.JSON).write_text(javascript.bases()[floor_biome.BASE], encoding="utf-8")
        return node_lint.biome(repo, repo, [biome_tool.NAME], [f"--config-path={folder}", *files])
