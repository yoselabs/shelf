"""The fix of row `stack.hidden-files` (D2b): widen what the node linter reads, drop a ruff exclude ruff's defaults already serve.

Two shapes, each a text edit of a config file `apply` performs; whatever the linters then report in the newly read code is the agent's.
- A tracked code folder inside a node service that Biome's `files.includes` does not reach: the folder joins `includes`, ahead of
  the negations (Biome reads the list in order).
- A ruff `exclude` entry that names a node service folder (its only purpose was keeping `node_modules` out, which ruff's defaults do) or
  `node_modules` itself: the entry goes. A replacing `exclude` left empty is removed, never emptied: `exclude = []` would drop the defaults.
Any other hider keeps the owner's choice: a reason in the allow file, or its removal.
"""

from __future__ import annotations

import posixpath
import re
from datetime import date
from typing import TYPE_CHECKING

from blueprint import hidden_files
from blueprint.config_at import as_table, files_under, join, norm, read_toml
from blueprint.exemption import lapsed
from blueprint.model import python_folder
from blueprint.profile import load_state
from blueprint.tools import Covered
from blueprint.tools import biome as biome_tool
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
    """The `includes` glob for a gap subject (`ui/dev/*`, `ui/main.mjs`) read from the biome folder."""
    inside = subject if folder == "." else subject.removeprefix(f"{folder}/")
    return inside[:-2] + "/**" if inside.endswith("/*") else inside


_LINE_WIDTH = 80  # Biome's default `formatter.lineWidth`: an array that fits stays on its line, one that does not breaks one entry a line


def _inline_array(text: str, found: re.Match[str], entries: list[str]) -> str:
    """The `includes` array written on one line (the match has no newline after `[`) as Biome would format it: broken when too long."""
    start = found.end(1) - 1
    close = text.find("]", start)
    body = text[start + 1 : close]
    line_start = text.rfind("\n", 0, start) + 1
    prefix = text[line_start:start]
    indent = prefix[: len(prefix) - len(prefix.lstrip())]
    tail = text[close + 1 : text.find("\n", close) if "\n" in text[close:] else len(text)]
    items = [f'"{e}"' for e in entries] + [m.group(0).rstrip(", \t") for m in _QUOTED.finditer(body)]
    one = f"{prefix}[{', '.join(items)}]{tail}"
    if "\n" in body or len(one) <= _LINE_WIDTH:
        return text[:start] + f"[{', '.join(items)}]" + text[close + 1 :]
    inner = f"{indent}  "
    return text[:start] + "[\n" + ",\n".join(f"{inner}{i}" for i in items) + f"\n{indent}]" + text[close + 1 :]


def _widen(entries: list[str]) -> Callable[[str], str]:
    def edit(text: str) -> str:
        found = _INCLUDES.search(text)
        if found is None:
            return text
        gap = found.group(2)
        if "\n" not in gap and "\n" not in text[found.end(1) : text.find("]", found.end(1))]:
            return _inline_array(text, found, entries)

        def put(match: re.Match[str]) -> str:
            lead = match.group(2) if "\n" in match.group(2) else ""
            sep = "," + (lead or " ")
            return match.group(1) + (lead or match.group(2)) + sep.join(f'"{e}"' for e in entries) + sep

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


def _allowed(repo: Path, subject: str) -> bool:
    """The owner wrote a reason (still holding) for hiding `subject`: the fix leaves it hidden, so a waiver survives the next apply."""
    today = date.today()  # noqa: DTZ011 -- an `until` is a calendar date in the owner's zone
    allow = as_table(read_toml(repo / hidden_files.ALLOW_FILE).get("allow"))
    return any(hidden_files.allowed(key, subject) and lapsed(entry, today) is None for key, entry in allow.items())


def _biome_widenings(repo: Path) -> dict[str, tuple[str, list[str]]]:
    """Biome config path -> (its node folder, the `includes` entries it gains): a gap the owner did not allow."""
    found = hidden_files.found(repo)
    out: dict[str, tuple[str, list[str]]] = {}
    for node in _node_folders(repo):
        head = f"{node}/" if node != "." else ""
        gaps = [h.subject for h in found if h.kind == _BIOME_GAP and h.subject.startswith(head) and not _allowed(repo, h.subject)]
        config = next((f"{node}/{n}".removeprefix("./") for n in biome_tool.FILES if (repo / node / n).is_file()), None)
        if gaps and config is not None and _INCLUDES.search((repo / config).read_text(encoding="utf-8")):
            out[config] = (node, [_gap_entry(g, node) for g in gaps])
    return out


def _dropped_python(repo: Path, folder: str) -> list[str]:
    """Repo paths of the tracked `.py` files a dropped ruff exclude puts back inside ruff's reach (a node folder's own python)."""
    nodes = _node_folders(repo)
    gone = {g for g in _ruff_entries(repo, folder, nodes) if g in nodes}
    return [f for f in files_under(repo, ".", (".py",)) if any(f.startswith(f"{g}/") for g in gone)]


def covered(repo: Path) -> list[Covered]:
    """What `edits` newly puts inside a linter's reach, read before it writes: the folder each linter runs in and the paths."""
    out = [Covered("biome", node, tuple(e.removesuffix("/**") for e in entries)) for node, entries in _biome_widenings(repo).values()]
    folder = python_folder(repo)
    if folder is not None and (files := _dropped_python(repo, folder)):
        out.append(Covered(ruff_tool.TOOL.id, folder, tuple(posixpath.relpath(f, folder) for f in files)))
    return out


def edits(repo: Path) -> dict[str, Callable[[str], str]]:
    """Path -> text rewrite for each shape that applies, or nothing."""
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
