"""The fix of row `stack.hidden-files` (D2b): widen what the node linter reads, drop a ruff exclude ruff's defaults already serve.

Two shapes, each a text edit of a config file `apply` performs; whatever the linters then report in the newly read code is the agent's.
- A tracked code folder inside a node service that Biome's `files.includes` does not reach: the folder joins `includes`, ahead of
  the negations (Biome reads the list in order).
- A ruff `exclude` entry that names a node service folder (its only purpose was keeping `node_modules` out, which ruff's defaults do) or
  `node_modules` itself: the entry goes. A replacing `exclude` left empty is removed, never emptied: `exclude = []` would drop the defaults.
Any other hider keeps the owner's choice: a reason in the allow file, or its removal.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

from blueprint import hidden_files
from blueprint.config_at import files_under, join, norm
from blueprint.model import python_folder
from blueprint.profile import load_state
from blueprint.tools import biome as biome_tool

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

_BIOME_GAP = "biome includes does not reach it"
_INCLUDES = re.compile(r'("files"\s*:\s*\{[^{}]*?"includes"\s*:\s*\[)(\s*)', re.DOTALL)
_EXCLUDE = re.compile(r"(?m)^(?P<key>[ \t]*(?P<extend>extend-)?exclude)[ \t]*=[ \t]*\[(?P<body>[^\]]*)\][ \t]*\n?")
_QUOTED = re.compile(r"""(?P<quote>["'])(?P<value>(?:\\.|(?!(?P=quote)).)*)(?P=quote)[ \t]*,?[ \t]*""")
_RUFF_FILES = ("pyproject.toml", "ruff.toml", ".ruff.toml")


def _node_folders(repo: Path) -> list[str]:
    return sorted({m.path for m in load_state(repo).modules if m.stack == "node"})


def _gap_entry(subject: str, folder: str) -> str:
    """The `includes` glob for a gap subject (`ui/dev/*`, `ui/main.mjs`) read from the biome folder."""
    inside = subject if folder == "." else subject.removeprefix(f"{folder}/")
    return inside[:-2] + "/**" if inside.endswith("/*") else inside


def _widen(entries: list[str]) -> Callable[[str], str]:
    def edit(text: str) -> str:
        def put(found: re.Match[str]) -> str:
            gap = found.group(2)
            lead = gap if "\n" in gap else ""
            sep = "," + (lead or " ")
            return found.group(1) + (lead or gap) + sep.join(f'"{e}"' for e in entries) + sep

        return _INCLUDES.sub(put, text, count=1)

    return edit


def _drop(gone: frozenset[str], folder: str) -> Callable[[str], str]:
    """Remove the exclude entries whose repo path is in `gone`; a replacing `exclude` left with nothing loses its key."""

    def edit(text: str) -> str:
        def one(found: re.Match[str]) -> str:
            kept = [m.group(0) for m in _QUOTED.finditer(found.group("body")) if join(norm(m.group("value")), folder) not in gone]
            if len(kept) == len(_QUOTED.findall(found.group("body"))):
                return found.group(0)
            if not kept and not found.group("extend"):
                return ""
            body = "".join(kept).rstrip(", \t")
            return f"{found.group('key')} = [{body}]\n"

        return _EXCLUDE.sub(one, text)

    return edit


def _ruff_entries(repo: Path, folder: str, nodes: list[str]) -> frozenset[str]:
    """Repo paths of ruff excludes to drop: `node_modules` anywhere, and a node folder whose tracked `.py` files they hide."""
    subjects = {h.subject for h in hidden_files.found(repo) if h.kind.startswith("ruff") and "exclude" in h.kind}
    files = set(files_under(repo, ".", (".py",)))
    gone = {s for s in subjects if s in nodes and any(f.startswith(f"{s}/") for f in files)}
    return frozenset(gone | {join(e, folder) for e in ("node_modules", "**/node_modules", "*/node_modules")})


def edits(repo: Path) -> dict[str, Callable[[str], str]]:
    """Path -> text rewrite for each shape that applies, or nothing."""
    found = hidden_files.found(repo)
    nodes = _node_folders(repo)
    out: dict[str, Callable[[str], str]] = {}
    for node in nodes:
        gaps = [
            _gap_entry(h.subject, node) for h in found if h.kind == _BIOME_GAP and h.subject.startswith(f"{node}/" if node != "." else "")
        ]
        config = next((f"{node}/{n}".removeprefix("./") for n in biome_tool.FILES if (repo / node / n).is_file()), None)
        if gaps and config is not None and _INCLUDES.search((repo / config).read_text(encoding="utf-8")):
            out[config] = _widen(gaps)
    folder = python_folder(repo)
    if folder is not None:
        gone = _ruff_entries(repo, folder, nodes)
        drop = _drop(gone, folder)
        for name in _RUFF_FILES:
            path = f"{folder}/{name}".removeprefix("./")
            if (repo / path).is_file() and drop(text := (repo / path).read_text(encoding="utf-8")) != text:
                out[path] = drop
    return out
