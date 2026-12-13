"""docs/agents/: every file the AGENTS.md block links, rendered whole by `blueprint gate render` (shelf-m9xf.2).

The text is the any-knowledge template; each `{{name}}` comes from `[agents]` in the repo's blueprint.toml. A rendered file starts with
`HEADER`; a file without it is hand-written and never overwritten: `render --check` names it until the repo moves its own text to
AGENTS.md (outside the markers) or to `[agents]`, and deletes it. A rendered file the block no longer links is removed.
"""

from __future__ import annotations

import re
import tomllib
from typing import TYPE_CHECKING

from blueprint import agents_block, config, template
from blueprint.profile import STATE_FILE

if TYPE_CHECKING:
    from pathlib import Path

HEADER = "<!-- rendered by `blueprint gate render`: never edit -->\n"
HAND_WRITTEN = (
    "hand-written, never overwritten: move the repo's own text to AGENTS.md outside the blueprint markers "
    "or to [agents] values, delete the file, run `blueprint gate render`"
)
_LINK = re.compile(r"docs/agents/([a-z0-9-]+)\.md")
_PLACEHOLDER = re.compile(r"\{\{([a-z_]+)\}\}")


def names(repo: Path) -> list[str]:
    """The docs the rendered block links, in order."""
    block = agents_block.block(repo)
    return list(dict.fromkeys(_LINK.findall(block))) if block else []


def values(repo: Path) -> dict[str, str]:
    """`[agents]` of the repo's blueprint.toml, as strings."""
    return config.state(repo)[0].agents


def _retired(path: Path) -> set[str]:
    prefix = f"agent-doc templates unavailable: invalid manifest {path}: "
    try:
        manifest = tomllib.loads(path.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as exc:
        message = f"{prefix}invalid TOML: {exc}"
        raise ModuleNotFoundError(message) from exc
    groups: dict[str, set[str]] = {}
    for key in ("required", "retired"):
        if key not in manifest:
            message = f"{prefix}missing `{key}`"
            raise ModuleNotFoundError(message)
        items = manifest[key]
        if not isinstance(items, list) or not all(isinstance(item, str) for item in items):
            message = f"{prefix}`{key}` must be an array of strings"
            raise ModuleNotFoundError(message)
        groups[key] = set(items)
        if len(groups[key]) != len(items):
            message = f"{prefix}`{key}` must contain unique strings"
            raise ModuleNotFoundError(message)
    if groups["required"] & groups["retired"]:
        message = f"{prefix}required and retired must be disjoint"
        raise ModuleNotFoundError(message)
    return groups["retired"]


def require_templates(repo: Path) -> Path:
    """Validate templates for both the current managed block and the block about to replace it."""
    folder = template.require_templates(["agents-md-block.md", "agent-docs.toml"])
    retired = _retired(folder / "agent-docs.toml")
    path = repo / agents_block.FILE
    current = agents_block.region(path.read_text(encoding="utf-8"), agents_block.BEGIN, agents_block.END) if path.is_file() else None
    # Only declared retirements may disappear from the old block; the new block always needs its templates.
    linked = set(names(repo)) | (set(_LINK.findall(current or "")) - retired)
    return template.require_templates(f"agents/{name}.md" for name in linked)


def rendered(repo: Path) -> tuple[dict[str, str], dict[str, list[str]]]:
    """`({path: text}, {path: missing keys})` for every linked doc; missing templates raise."""
    folder = require_templates(repo)
    given = values(repo)
    texts: dict[str, str] = {}
    missing: dict[str, list[str]] = {}
    for name in names(repo):
        source = folder / "agents" / f"{name}.md"
        body = source.read_text(encoding="utf-8")
        path = f"{template.FOLDER}/{name}.md"
        if lacking := [k for k in dict.fromkeys(_PLACEHOLDER.findall(body)) if k not in given]:
            missing[path] = lacking
            continue
        texts[path] = HEADER + _PLACEHOLDER.sub(lambda m: given[m[1]], body)
    return texts, missing


def _unlinked(repo: Path, texts: dict[str, str], missing: dict[str, list[str]]) -> list[str]:
    """Rendered files on disk that no linked doc accounts for: stale."""
    folder = repo / template.FOLDER
    if not folder.is_dir():
        return []
    known = set(texts) | set(missing)
    return sorted(
        f"{template.FOLDER}/{p.name}"
        for p in folder.glob("*.md")
        if f"{template.FOLDER}/{p.name}" not in known and p.read_text(encoding="utf-8").startswith(HEADER)
    )


def _ours(current: str, text: str) -> bool:
    """Whether blueprint may overwrite `current`: rendered before, or an old copy equal to the render without its header."""
    return current.startswith(HEADER) or current == text.removeprefix(HEADER)


def drift(repo: Path) -> list[str]:
    """One line per docs/agents file that differs from what renders, lacks a value, is hand-written, or is stale."""
    if not agents_block.on(repo):
        return []
    try:
        texts, missing = rendered(repo)
    except ModuleNotFoundError as exc:
        return [str(exc)]
    found = [f"{path}: set `{key}` under [agents] in {STATE_FILE}" for path, keys in missing.items() for key in keys]
    for path, text in texts.items():
        target = repo / path
        if not target.is_file():
            found.append(f"{path}: missing")
        elif (current := target.read_text(encoding="utf-8")) != text:
            why = "differs from what the blueprint renders (never edit it)" if _ours(current, text) else HAND_WRITTEN
            found.append(f"{path}: {why}")
    found += [f"{path}: no longer rendered" for path in _unlinked(repo, texts, missing)]
    return found


def write(repo: Path) -> list[str]:
    """Write each renderable doc that is missing or rendered before, remove stale ones; return what changed."""
    if not agents_block.on(repo):
        return []
    texts, missing = rendered(repo)
    changed: list[str] = []
    for path, text in texts.items():
        target = repo / path
        if target.is_file():
            current = target.read_text(encoding="utf-8")
            if current == text or not _ours(current, text):
                continue
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
        changed.append(path)
    for path in _unlinked(repo, texts, missing):
        (repo / path).unlink()
        changed.append(f"{path} (removed)")
    return changed
