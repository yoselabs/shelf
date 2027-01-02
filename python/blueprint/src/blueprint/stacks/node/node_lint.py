from __future__ import annotations

import json
import posixpath
import sys
import tempfile
from dataclasses import replace
from pathlib import Path, PurePosixPath
from typing import TYPE_CHECKING

import stream_proc

from blueprint import approvals, code_files, comment_ban, findings
from blueprint.floor.judge import paths
from blueprint.model_walk import walk_cache
from blueprint.stacks.node import discovery, node_gate, node_openapi
from blueprint.stacks.node.design_rules import node_design
from blueprint.stacks.node.floor import javascript
from blueprint.stacks.node.settings import resolve_settings
from blueprint.stacks.node.tools import floor_biome, floor_tsc
from blueprint.stacks.node.tools import typescript as typescript_tool

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

_TIMEOUT = 3600.0
_NOT_RUN = 2


def _report(
    tool: str, repo: Path, folder: Path, argv: list[str], parse: Callable[[str], list[tuple[str, str, int, str]]]
) -> findings.Found:
    try:
        done = stream_proc.completed_text(
            argv, cwd=folder, capture_output=True, errors="replace", check=False, timeout=_TIMEOUT
        )  # lossy-ok: display
    except FileNotFoundError:
        return findings.Found(tool, {}, failed=f"{argv[0]} is not installed -- run just tools")

    def items(out: str) -> list[tuple[str, str, int, str]]:
        found = parse(out)
        if done.returncode and not found:
            message = "the tool failed and named no finding"
            raise ValueError(message)
        return found

    return findings.read_report(tool, repo, folder, done, items)


def biome(repo: Path, folder: Path, command: Sequence[str], targets: Sequence[str]) -> findings.Found:
    options = [target for target in targets if target.startswith("-")]
    files = code_files.authored([target for target in targets if not target.startswith("-")], folder)
    if not files:
        return findings.Found(floor_biome.NAME, {})
    found = _report(floor_biome.NAME, repo, folder, [*command, *floor_biome.CHECK, *options, *files], floor_biome.rows)
    layout = {"biome:format", "biome:assist/source/organizeImports"}
    judged = set(code_files.laid_out([path for _, path in found.lines], repo))
    return replace(found, lines={key: lines for key, lines in found.lines.items() if key[0] not in layout or key[1] in judged})


def tsc(repo: Path, folder: Path) -> findings.Found:
    if not set(code_files.listed(repo, code_files.NODE) or []).intersection(under_folder(repo, folder)):
        return findings.Found(floor_tsc.NAME, {})
    rel = folder.relative_to(repo).as_posix()
    part = discovery.part(repo, rel)
    config = resolve_settings(repo, part).configs.get("types")
    project = ["--project", str(repo / config.path)] if config and config.origin == "workspace" else []
    return _report(floor_tsc.NAME, repo, folder, [*node_gate.RUN.split(), floor_tsc.NAME, *floor_tsc.CHECK, *project], floor_tsc.rows)


def _own_tsconfig(repo: Path, file: str) -> Path | None:
    for folder in PurePosixPath(file).parents:
        if (found := repo / folder / typescript_tool.TSCONFIG).is_file():
            return found
    return None


def _type_roots(repo: Path, files: Sequence[str]) -> list[str]:
    folders = dict.fromkeys(folder for file in files for folder in PurePosixPath(file).parents)
    return [str(found) for folder in folders if (found := repo / folder / floor_biome.INSTALLED / "@types").is_dir()]


def _checked_under(repo: Path, config: Path | None, files: Sequence[str]) -> findings.Found:
    with tempfile.TemporaryDirectory() as folder:
        base = Path(folder) / floor_tsc.BASE
        base.write_text(javascript.bases()[floor_tsc.BASE], encoding="utf-8")
        written = Path(folder) / typescript_tool.TSCONFIG
        settings = {
            "extends": str(base if config is None else config),
            "compilerOptions": {"noEmit": True} | ({"typeRoots": roots} if (roots := _type_roots(repo, files)) else {}),
            "include": list[str](),
            "files": [str(repo / f) for f in files],
        }
        written.write_text(json.dumps(settings), encoding="utf-8")
        return _report(floor_tsc.NAME, repo, repo, [floor_tsc.NAME, *floor_tsc.CHECK, "-p", str(written)], floor_tsc.rows)


def loose_tsc(repo: Path, files: Sequence[str]) -> findings.Found | None:
    grouped: dict[Path | None, list[str]] = {}
    for path in code_files.authored(list(files), repo):
        file = posixpath.normpath(path)
        if file.endswith(floor_tsc.SOURCES):
            grouped.setdefault(_own_tsconfig(repo, file), []).append(file)
    if not grouped:
        return None
    lines: dict[tuple[str, str], tuple[str, ...]] = {}
    warnings: tuple[str, ...] = ()
    for config, group in grouped.items():
        found = _checked_under(repo, config, group)
        if found.failed:
            return found
        warnings += found.warnings
        lines.update({key: said for key, said in found.lines.items() if key[1] in group or key[0].endswith(":config")})
    return findings.Found(floor_tsc.NAME, lines, warnings)


def folder_biome(repo: Path, folder: Path) -> findings.Found:
    rel = folder.resolve().relative_to(repo.resolve()).as_posix()
    files = [posixpath.relpath(repo / path, folder) for path in paths(repo) if rel == "." or path.startswith(f"{rel}/")]
    if not code_files.authored(files, folder):
        return findings.Found(floor_biome.NAME, {})
    command = [*node_gate.RUN.split(), floor_biome.NAME]
    samples = [*code_files.sample_folders(files, folder), *(posixpath.relpath(repo / path, folder) for path in code_files.built(repo))]
    part = discovery.part(repo, rel)
    selected = resolve_settings(repo, part).configs.get("lint")
    config = repo / selected.path if selected else None
    if not samples:
        return biome(repo, folder, command, [f"--config-path={config}", "."] if selected and selected.origin == "workspace" else ["."])
    with tempfile.NamedTemporaryFile(mode="w", prefix=".blueprint-biome-", suffix=".json", dir=folder, encoding="utf-8") as written:
        settings = {
            **({"extends": [str(config)]} if config else {}),
            "files": {"includes": ["..." if config else "**", *(f"!!{path}/**" for path in samples), f"!!{Path(written.name).name}"]},
        }
        written.write(json.dumps(settings))
        written.flush()
        found = biome(repo, folder, command, [f"--config-path={written.name}", "."])
        generated = Path(written.name).relative_to(repo).as_posix()
        return replace(found, lines={key: lines for key, lines in found.lines.items() if key != ("biome:format", generated)})


def under_folder(repo: Path, folder: Path) -> list[str]:
    rel = folder.resolve().relative_to(repo.resolve()).as_posix()
    outputs = tuple(f"{output}/" for output in code_files.built(repo))
    authored = (p for p in code_files.authored(paths(repo), repo) if not p.startswith(outputs))
    return [p for p in authored if rel == "." or p.startswith(f"{rel}/")]


def floor_and_comments(repo: Path, files: Sequence[str], known: Sequence[str] | None = None) -> int:
    problems = javascript.problems(repo, approvals.local_today(), known)
    for line in problems:
        sys.stdout.write(f"rule-floor: {line}\n")
    listed = set(known if known is not None else (code_files.listed(repo, code_files.NODE) or ()))
    banned = comment_ban.judge(repo, [f for f in files if f in listed])
    return max(1 if problems else 0, banned)


def lint(repo: Path, folder: Path) -> int:
    with walk_cache():
        all_files = node_design.sources(repo)
        files = under_folder(repo, folder)
        floor_code = floor_and_comments(repo, files, all_files)
        return max(floor_code, findings.judge(repo, folder_biome(repo, folder), files), node_design.judge(repo, files, all_files))


def types(repo: Path, folder: Path) -> int:
    return findings.judge(repo, tsc(repo, folder), under_folder(repo, folder))


def run(step: str, repo: Path, folder: Path) -> int:
    try:
        return {"folder-lint": lint, "folder-types": types, "folder-openapi": node_openapi.check}[step](repo.resolve(), folder.resolve())
    except ValueError as exc:
        sys.stderr.write(f"{step}: {exc}\n")
        return _NOT_RUN
