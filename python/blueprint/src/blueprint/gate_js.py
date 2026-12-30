from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path
from typing import TYPE_CHECKING

from blueprint import code_files, config, findings, gate_py, node_gate, node_lint, parts_folder
from blueprint.design_rules import node_design
from blueprint.floor import javascript
from blueprint.tools import biome as biome_tool
from blueprint.tools import floor_biome, floor_tsc
from blueprint.tools import typescript as typescript_tool

if TYPE_CHECKING:
    from blueprint.listing import FileListing


_CONFIGS = (
    findings.RECORD,
    config.STATE_FILE,
    *(f"{parts_folder.FOLDER}/{name}" for name in (floor_biome.BASE, floor_tsc.BASE)),
    *floor_biome.CONFIGS,
    floor_biome.PACKAGES,
    typescript_tool.TSCONFIG,
)
_EVERY_FILE_BUT_A_NESTED_CONFIG = ["**", *(f"!!**/{name}" for name in floor_biome.CONFIGS)]


def loose(repo: Path, known: FileListing | None = None) -> list[str] | None:
    return loose_from(repo, code_files.listed(repo, code_files.NODE, known))


def loose_from(repo: Path, files: list[str] | None) -> list[str] | None:
    if not files:
        return files
    plan = node_gate.plan(repo)
    if plan is None or not any((repo / plan.folder / name).is_file() for name in biome_tool.FILES):
        return files
    return [] if plan.folder == "." else [f for f in files if not f.startswith(f"{plan.folder}/")]


def untyped(repo: Path, files: list[str]) -> list[str]:
    typed = [
        folder
        for folder in node_gate.node_folders(repo)
        if (repo / folder / node_gate.LOCKFILE).is_file() and (repo / folder / typescript_tool.TSCONFIG).is_file()
    ]
    return [f for f in files if f.endswith(floor_tsc.SOURCES) and not any(folder == "." or f.startswith(f"{folder}/") for folder in typed)]


def js_lint(repo: Path, *, whole: bool) -> int:
    files = loose(repo)
    if files is None:
        sys.stderr.write("js-lint: git cannot list the files of this repository\n")
        return 2
    files = code_files.authored(files, repo)
    all_files = node_design.sources(repo)
    if not whole and (picked := gate_py.changed(repo, ["*"], _CONFIGS, scope="changed")) is not None:
        files = [f for f in files if f in set(picked)]
    if not files:
        sys.stdout.write("skipped js-lint: no JavaScript file changed\n")
        return 0
    sys.stdout.write(f"gate-note: {len(files)} files\n")
    sys.stdout.flush()
    code = node_lint.floor_and_comments(repo, files)
    code = max(code, node_design.judge(repo, files, all_files))
    code = max(code, findings.judge(repo, lint_loose(repo, files), files))
    typed = node_lint.loose_tsc(repo, untyped(repo, files))
    return code if typed is None else max(code, findings.judge(repo, typed, files))


def lint_loose(repo: Path, files: list[str]) -> findings.Found:
    with tempfile.TemporaryDirectory() as folder:
        config = {**javascript.biome_base(), "files": {"includes": _EVERY_FILE_BUT_A_NESTED_CONFIG}}
        (Path(folder) / biome_tool.JSON).write_text(json.dumps(config), encoding="utf-8")
        return node_lint.biome(repo, repo, [biome_tool.NAME], [f"--config-path={folder}", *files])
