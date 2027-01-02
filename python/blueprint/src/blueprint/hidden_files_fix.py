from __future__ import annotations

import posixpath
import re
from datetime import date
from typing import TYPE_CHECKING

from blueprint import hidden_files
from blueprint.config_at import as_table, files_under, join, norm, read_toml
from blueprint.exemption import Shape
from blueprint.model_walk import python_folder
from blueprint.profile import load_state
from blueprint.stacks.node.tools import biome as biome_tool
from blueprint.stacks.node.tools import floor_biome
from blueprint.tools import Covered
from blueprint.tools import ruff as ruff_tool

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
    inside = subject if folder == "." else subject.removeprefix(f"{folder}/")
    return inside[:-2] + "/**" if inside.endswith("/*") else inside


def _widen(entries: list[str]) -> Callable[[str], str]:

    def edit(text: str) -> str:
        def put(match: re.Match[str]) -> str:
            lead = match.group(2) if "\n" in match.group(2) else ""
            sep = "," + (lead or " ")
            return match.group(1) + (lead or match.group(2)) + sep.join(f'"{e}"' for e in entries) + sep

        return _INCLUDES.sub(put, text, count=1)

    return edit


def _drop(gone: frozenset[str], folder: str) -> Callable[[str], str]:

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
    subjects = {h.subject for h in hidden_files.found(repo) if h.kind.startswith("ruff") and "exclude" in h.kind}
    files = set(files_under(repo, ".", (".py",)))
    gone = {s for s in subjects if s in nodes and any(f.startswith(f"{s}/") for f in files)}
    return frozenset(gone | {join(e, folder) for e in ("node_modules", "**/node_modules", "*/node_modules")})


def _allowed(repo: Path, subject: str) -> bool:
    today = date.today()  # noqa: DTZ011
    allow = as_table(read_toml(repo / hidden_files.ALLOW_FILE).get("allow"))
    return any(hidden_files.allowed(key, subject) and Shape.ALLOW.parse(entry).lapsed(today) is None for key, entry in allow.items())


def _biome_widenings(repo: Path) -> dict[str, tuple[str, list[str]]]:
    found = hidden_files.found(repo)
    out: dict[str, tuple[str, list[str]]] = {}
    configs = [path for node in _node_folders(repo) for path in files_under(repo, node, biome_tool.FILES)]
    folders = {posixpath.dirname(path) or "." for path in configs if floor_biome.INSTALLED not in path.split("/")}
    for node in sorted(folders):
        head = f"{node}/" if node != "." else ""
        gaps = [h.subject for h in found if h.kind == _BIOME_GAP and h.subject.startswith(head) and not _allowed(repo, h.subject)]
        config = next((f"{node}/{n}".removeprefix("./") for n in biome_tool.FILES if (repo / node / n).is_file()), None)
        if gaps and config is not None and _INCLUDES.search((repo / config).read_text(encoding="utf-8")):
            out[config] = (node, [_gap_entry(g, node) for g in gaps])
    return out


def _dropped_python(repo: Path, folder: str) -> list[str]:
    nodes = _node_folders(repo)
    gone = {g for g in _ruff_entries(repo, folder, nodes) if g in nodes}
    return [f for f in files_under(repo, ".", (".py",)) if any(f.startswith(f"{g}/") for g in gone)]


def written_configs(repo: Path) -> list[Covered]:
    return [Covered("biome", node, (posixpath.basename(config),)) for config, (node, _) in _biome_widenings(repo).items()]


def covered(repo: Path) -> list[Covered]:
    out = [Covered("biome", node, tuple(e.removesuffix("/**") for e in entries)) for node, entries in _biome_widenings(repo).values()]
    folder = python_folder(repo)
    if folder is not None and (files := _dropped_python(repo, folder)):
        out.append(Covered(ruff_tool.TOOL.id, folder, tuple(posixpath.relpath(f, folder) for f in files)))
    return out


def edits(repo: Path) -> dict[str, Callable[[str], str]]:
    out: dict[str, Callable[[str], str]] = {config: _widen(entries) for config, (_, entries) in _biome_widenings(repo).items()}
    nodes = _node_folders(repo)
    folder = python_folder(repo)
    if folder is not None:
        gone = _ruff_entries(repo, folder, nodes)
        drop = _drop(gone, folder)
        for name in _RUFF_FILES:
            path = f"{folder}/{name}".removeprefix("./")
            if (repo / path).is_file() and drop(text := (repo / path).read_text(encoding="utf-8")) != text:
                out[path] = drop
    return out
