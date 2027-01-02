from __future__ import annotations

import subprocess
import tomllib
from collections import Counter
from pathlib import PurePosixPath
from typing import TYPE_CHECKING

from blueprint import code_files, escape_scan, node_gate, sample_data
from blueprint.config_at import files_under, reaches
from blueprint.model_walk import as_tables
from blueprint.projects import fixture_roots
from blueprint.stacks.node import node_build_outputs
from blueprint.stacks.node.tools import floor_tsc, typescript_config
from blueprint.stacks.node.tools import typescript as typescript_tool
from blueprint.stacks.node.tools.typescript_config import SUFFIXES, Programs
from blueprint.stacks.node.tools.typescript_gate import Commands, FloorCommands

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable
    from pathlib import Path

    from blueprint.escape_scan import Key
    from blueprint.listing import FileListing

RULE = typescript_config.RULE
RECORD = typescript_config.RECORD


def _program_coverage(names: list[str], read: Callable[[str], str | None], commands: Commands) -> set[str]:
    programs = Programs(names, read, reaches)
    checked = programs.imports(commands.files) | commands.unresolved_files
    for path, build, resolve in commands.configs:
        checked |= programs.checked(path, build=build, resolve=resolve)
    return checked


def _reader(repo: Path) -> Callable[[str], str | None]:
    def read(path: str) -> str | None:
        file = repo / path
        return file.read_text(encoding="utf-8") if file.is_file() else None

    return read


def checked(repo: Path) -> set[str]:
    names = files_under(repo, ".", ("",))
    read = _reader(repo)
    commands = FloorCommands(read, names=names)
    commands.programs()
    programs = Programs(names, read, reaches)
    covered = set[str]()
    queue = list(commands.configs)
    seen = set[str]()
    while queue:
        path, build, resolve = queue.pop()
        path = programs.config_path(path)
        if path in seen or not floor_tsc.judged(PurePosixPath(path).name):
            continue
        seen.add(path)
        covered |= programs.checked(path, build=False, resolve=resolve)
        if build:
            queue.extend((ref, True, resolve) for ref in programs.config(path).references)
    return covered


def source_suffixes(repo: Path, folder: str) -> tuple[str, ...]:
    path = str(PurePosixPath(folder) / typescript_tool.TSCONFIG)
    if not (repo / path).is_file():
        return SUFFIXES
    return Programs(files_under(repo, ".", ("",)), _reader(repo), reaches).config(path).suffixes


def _measure(repo: Path, names: list[str], read: Callable[[str], str | None]) -> Counter[Key]:
    sources = [p for p in names if p.endswith(SUFFIXES)]
    if not sources:
        return Counter()
    roots = (".", *fixture_roots(repo))
    outputs = node_build_outputs.proved(repo)
    sources = [p for p in sources if sample_data.position(p, roots) is None and not any(p.startswith(f"{folder}/") for folder in outputs)]
    if not sources:
        return Counter()
    commands = Commands(read, names=names)
    commands.programs()
    checked = _program_coverage(names, read, commands)
    state = tomllib.loads(read(".config/blueprint.toml") or "")
    modules = as_tables(state.get("module"))
    typed = [
        str(m.get("path", "."))
        for m in modules
        if m.get("stack") == code_files.NODE
        and read(str(PurePosixPath(str(m.get("path", "."))) / typescript_tool.TSCONFIG)) is not None
        and read(str(PurePosixPath(str(m.get("path", "."))) / node_gate.LOCKFILE)) is not None
    ]
    if commands.loose:
        checked.update(p for p in sources if not any(folder == "." or p.startswith(folder + "/") for folder in typed))
    return Counter({(RULE, p): 1 for p in sources if p not in checked})


def measure(repo: Path, files: FileListing | None = None) -> Counter[Key]:
    names = files_under(repo, ".", ("",)) if files is None else sorted({*files.tracked, *files.untracked})
    return _measure(repo, names, _reader(repo))


def at_commit(repo: Path, commit: str, paths: Iterable[str]) -> Counter[Key]:
    selected = list(paths)
    if not selected:
        return Counter()
    done = subprocess.run(["git", "ls-tree", "-r", "--name-only", "-z", commit], cwd=repo, capture_output=True, check=False, timeout=60)
    if done.returncode:
        message = f"cannot list TypeScript programs at {commit}"
        raise ValueError(message)
    names = [p for p in done.stdout.decode().split("\0") if p]
    texts: dict[str, str | None] = {}

    def read(path: str) -> str | None:
        path = str(PurePosixPath(path))
        if path not in texts:
            texts[path] = escape_scan.file_at(repo, commit, path) if path in names else None
        return texts[path]

    found = _measure(repo, names, read)
    authored = set(code_files.authored(selected, repo))
    return Counter({key: n for key, n in found.items() if key[1] in authored})
