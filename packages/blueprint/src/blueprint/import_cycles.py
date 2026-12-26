from __future__ import annotations

import configparser
import sys
import tomllib
from collections import deque
from contextlib import contextmanager
from typing import TYPE_CHECKING

import grimp

from blueprint.tools.importlinter import read_config

if TYPE_CHECKING:
    from collections.abc import Generator
    from pathlib import Path


def _text(folder: Path, name: str) -> str | None:
    path = folder / name
    return path.read_text(encoding="utf-8") if path.is_file() else None


def _roots(folder: Path) -> list[str]:
    def toml(name: str) -> dict[str, object]:
        text = _text(folder, name)
        return tomllib.loads(text) if text is not None else {}

    config = read_config(lambda name: _text(folder, name), toml, "")
    return sorted(config.roots) if config else []


@contextmanager
def _on_path(folder: Path) -> Generator[None]:
    saved = list(sys.path)
    sys.path[:0] = [str(folder), str(folder / "src")]
    try:
        yield
    finally:
        sys.path[:] = saved


def _graph(roots: list[str]) -> dict[str, set[str]]:
    first, *rest = roots
    found = grimp.build_graph(first, *rest, cache_dir=None)
    return {module: found.find_modules_directly_imported_by(module) for module in found.modules}


def _way_back(graph: dict[str, set[str]], start: str, end: str) -> list[str]:
    came_from = {start: start}
    queue = deque([start])
    while queue:
        module = queue.popleft()
        for imported in sorted(graph[module]):
            if imported not in came_from:
                came_from[imported] = module
                queue.append(imported)
    if end not in came_from:
        return []
    path = [end]
    while path[-1] != start:
        path.append(came_from[path[-1]])
    return path[::-1]


def cycles(graph: dict[str, set[str]]) -> list[list[str]]:
    found: list[list[str]] = []
    seen: set[str] = set()
    for module in sorted(graph):
        if module in seen:
            continue
        for imported in sorted(graph[module]):
            if back := _way_back(graph, imported, module):
                found.append([module, *back])
                seen.update(back)
                break
    return found


def check(folder: Path) -> int:
    try:
        roots = _roots(folder)
        if not roots:
            sys.stdout.write("skipped cycles: no root package declared\n")
            return 0
        with _on_path(folder):
            found = cycles(_graph(roots))
    except (OSError, ValueError, configparser.Error) as error:
        sys.stderr.write(f"cycles: the import graph cannot be built: {error}\n")
        return 2
    for cycle in found:
        sys.stdout.write(f"import cycle: {' -> '.join(cycle)}\n")
    if found:
        sys.stdout.write("cycles: move what both sides need to a module that imports neither; an import cycle has no exception\n")
        return 1
    sys.stdout.write(f"cycles: none between the modules of {len(roots)} root packages\n")
    return 0
