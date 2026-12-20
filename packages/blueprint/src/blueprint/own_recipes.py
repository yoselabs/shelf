"""The consumer's own just sources: root justfile, its `import`s and, for references only, its `mod` modules; never blueprint's parts."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

from blueprint import parts_folder
from blueprint.gate_graph import JUSTFILES

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

FOLDER = parts_folder.FOLDER

# `mod name` loads name.just, name/mod.just, name/justfile or name/.justfile; `mod name 'path'` names the file or folder.
_MOD = re.compile(r"(?m)^mod\??\s+([\w-]+)(?:\s+['\"]([^'\"]+)['\"])?")


def _mod_sources(base: Path, text: str) -> list[Path]:
    found: list[Path] = []
    for name, given in _MOD.findall(text):
        place = base / (given or name)
        found += [place] if given and not place.is_dir() else [base / f"{name}.just", *(place / f for f in ("mod.just", *JUSTFILES))]
    return found


def own_recipe_text(repo: Path) -> str:
    """The consumer's just sources, following nested imports but excluding rendered blueprint parts."""
    return _own_text(repo, lambda _base, _text: [])


def own_recipe_text_with_modules(repo: Path) -> str:
    """`own_recipe_text` plus the repo's `mod` modules: read only for recipe references, never for settings (a module's `set`
    lines are its own, never the root justfile's)."""
    return _own_text(repo, _mod_sources)


def _own_text(repo: Path, more: Callable[[Path, str], list[Path]]) -> str:
    return "\n".join(_own_sources(repo, more).values())


def own_recipe_files(repo: Path) -> dict[str, str]:
    """`own_recipe_text` by file: repo-relative path -> the file's text with its comment lines dropped."""
    return {path.relative_to(repo.resolve()).as_posix(): text for path, text in _own_sources(repo, lambda _base, _text: []).items()}


def _own_sources(repo: Path, more: Callable[[Path, str], list[Path]]) -> dict[Path, str]:
    pending = [repo / name for name in JUSTFILES]
    seen: dict[Path, str] = {}
    while pending:
        path = pending.pop().resolve()
        own_parts = any(path.is_relative_to((repo / f).resolve()) for f in (FOLDER, parts_folder.LEGACY))
        if path in seen or not path.is_relative_to(repo.resolve()) or not path.is_file() or own_parts:
            continue
        text = "\n".join(line for line in path.read_text().splitlines() if not line.lstrip().startswith("#"))
        seen[path] = text
        pending += [path.parent / name for name in re.findall(r"(?m)^import\??\s+['\"]([^'\"]+)['\"]", text)]
        pending += more(path.parent, text)
    return seen
