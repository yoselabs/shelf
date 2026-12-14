"""docs/agents/: every file the AGENTS.md block links, rendered whole by `blueprint gate render` (shelf-m9xf.2).

The text is the any-knowledge template; each `{{name}}` comes from `[agents]` in the repo's blueprint.toml. A rendered file starts with
`HEADER` with a body hash; edited bodies and files without the header are never overwritten. `render --check` names them until the
repo moves its own text to AGENTS.md (outside the markers) or to `[agents]`, and deletes them. Unedited, unlinked renders are removed.
"""

from __future__ import annotations

import os
import re
import tomllib
from errno import ELOOP
from hashlib import sha256
from typing import TYPE_CHECKING

from blueprint import agents_block, config, template
from blueprint.profile import STATE_FILE

if TYPE_CHECKING:
    from pathlib import Path

HEADER = "<!-- rendered by `blueprint gate render`"
_LEGACY_HEADER = f"{HEADER}: never edit -->\n"
_HASH_HEADER = re.compile(rf"{re.escape(HEADER)} sha256=([0-9a-f]{{16}}): never edit -->")
_EDITED = (
    "edited by hand since it was rendered; reconcile it (move its text to AGENTS.md or [agents]) then delete the file and render again"
)
_LEGACY_DRIFT = "legacy header, cannot tell an edit from an update; reconcile then render"
HAND_WRITTEN = (
    "hand-written, never overwritten: move the repo's own text to AGENTS.md outside the blueprint markers "
    "or to [agents] values, delete the file, run `blueprint gate render`"
)
_LINK = re.compile(r"docs/agents/([a-z0-9-]+)\.md")
_PLACEHOLDER = re.compile(r"\{\{([a-z_]+)\}\}")


def _failure(path: str, action: str, exc: UnicodeDecodeError | OSError) -> ModuleNotFoundError:
    reason = "invalid UTF-8" if isinstance(exc, UnicodeDecodeError) else (exc.strerror or type(exc).__name__).lower()
    subject = f"agent doc {path}" if path.startswith(f"{template.FOLDER}/") else path
    return ModuleNotFoundError(f"cannot {action} {subject}: {reason}", path=path)


def _writable_container(target: Path) -> bool:
    parent = target.parent
    while not parent.exists():
        if parent.is_symlink():
            return False
        parent = parent.parent
    return parent.is_dir() and os.access(parent, os.W_OK | os.X_OK)


def require_writable(repo: Path, path: str) -> None:
    """Refuse an unwritable render target before any mutation, including missing parent folders."""
    named = repo / path
    try:
        target = named.resolve()
    except (OSError, RuntimeError) as exc:
        reason = exc if isinstance(exc, OSError) else OSError(ELOOP, "symlink loop")
        raise _failure(path, "write", reason) from exc
    if target.is_dir():
        raise _failure(path, "write", IsADirectoryError(21, "is a directory"))
    if named.is_symlink() and not target.parent.is_dir():
        raise _failure(path, "write", FileNotFoundError(2, "symlink destination parent does not exist"))
    container = target if named.is_symlink() else named
    writable = os.access(target, os.W_OK) if target.exists() else _writable_container(container)
    if not writable:
        raise _failure(path, "write", PermissionError(13, "permission denied"))


def require_writable_directory(repo: Path, path: str) -> None:
    """Refuse a planned directory that cannot be created or populated."""
    target = repo / path
    if target.is_symlink() and not target.exists():
        raise _failure(path, "write", FileExistsError(17, "dangling directory symlink"))
    if target.exists() and not target.is_dir():
        raise _failure(path, "write", NotADirectoryError(20, "not a directory"))
    writable = os.access(target, os.W_OK | os.X_OK) if target.exists() else _writable_container(target)
    if not writable:
        raise _failure(path, "write", PermissionError(13, "permission denied"))


def require_removable(repo: Path, path: str) -> None:
    """Refuse a render target whose parent does not permit removal."""
    if not _writable_container(repo / path):
        raise _failure(path, "remove", PermissionError(13, "permission denied"))


def _read_doc(repo: Path, path: str) -> str | None:
    try:
        return (repo / path).read_text(encoding="utf-8")
    except FileNotFoundError:
        return None
    except (UnicodeDecodeError, OSError) as exc:
        raise _failure(path, "read", exc) from exc


def names(repo: Path) -> list[str]:
    """The docs the rendered block links, in order."""
    block = agents_block.block(repo)
    return list(dict.fromkeys(_LINK.findall(block))) if block else []


def values(repo: Path) -> dict[str, str]:
    """`[agents]` of the repo's blueprint.toml, as strings."""
    return config.state(repo)[0].agents


def _retired(path: Path) -> set[str]:
    prefix = f"agent-doc templates unavailable: invalid manifest {path.name}: "
    try:
        manifest = tomllib.loads(path.read_text(encoding="utf-8"))
    except UnicodeDecodeError as exc:
        message = f"agent-doc templates unavailable: unreadable manifest {path.name}: invalid UTF-8"
        raise ModuleNotFoundError(message) from exc
    except OSError as exc:
        message = f"agent-doc templates unavailable: unreadable manifest {path.name}: {exc.strerror or type(exc).__name__}"
        raise ModuleNotFoundError(message) from exc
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
    template.require_templates(f"agents/{name}.md" for name in groups["required"])
    return groups["retired"]


def require_templates(repo: Path) -> Path:
    """Validate templates and stale docs before render or init can write anything."""
    folder = template.require_templates(["agents-md-block.md", "agent-docs.toml"])
    retired = _retired(folder / "agent-docs.toml")
    path = repo / agents_block.FILE
    current = agents_block.region(path.read_text(encoding="utf-8"), agents_block.BEGIN, agents_block.END) if path.is_file() else None
    # Only declared retirements may disappear from the old block; the new block always needs its templates.
    linked = set(names(repo)) | (set(_LINK.findall(current or "")) - retired)
    folder = template.require_templates(f"agents/{name}.md" for name in linked)
    for name in sorted(linked):
        agents_block.read_template(folder, f"agents/{name}.md")
    known = {f"{template.FOLDER}/{name}.md" for name in names(repo)}
    for doc in sorted(known):
        _read_doc(repo, doc)
    _unlinked(repo, known)
    return folder


def rendered(repo: Path) -> tuple[dict[str, str], dict[str, list[str]]]:
    """`({path: text}, {path: missing keys})` for every linked doc; missing templates raise."""
    folder = require_templates(repo)
    given = values(repo)
    texts: dict[str, str] = {}
    missing: dict[str, list[str]] = {}
    for name in names(repo):
        body = agents_block.read_template(folder, f"agents/{name}.md")
        path = f"{template.FOLDER}/{name}.md"
        if lacking := [k for k in dict.fromkeys(_PLACEHOLDER.findall(body)) if k not in given]:
            missing[path] = lacking
            continue
        body = _PLACEHOLDER.sub(lambda m: given[m[1]], body)
        texts[path] = f"{HEADER} sha256={_digest(body)}: never edit -->\n{body}"
    return texts, missing


def template_diagnostics(repo: Path) -> list[str]:
    """Name template or AGENTS.md detection failures before projecting render drift."""
    try:
        if agents_block.on(repo):
            require_templates(repo)
    except ModuleNotFoundError as exc:
        if not exc.path or exc.path == agents_block.FILE:
            return [f"  {exc}"]
    return []


def _unlinked(repo: Path, known: set[str]) -> dict[str, bool]:
    """Stale rendered files and whether their bodies were edited; unreadable candidates raise."""
    folder = repo / template.FOLDER
    stale: dict[str, bool] = {}
    if folder.is_dir():
        for target in sorted(folder.glob("*.md")):
            path = f"{template.FOLDER}/{target.name}"
            if path in known:
                continue
            current = _read_doc(repo, path)
            if current is not None and current.startswith(HEADER):
                stale[path] = _edited(current)
    return stale


def _digest(body: str) -> str:
    return sha256(body.encode("utf-8")).hexdigest()[:16]


def _edited(current: str) -> bool:
    if not current.startswith(HEADER):
        return False
    header, _, body = current.partition("\n")
    hashed = _HASH_HEADER.fullmatch(header)
    # A damaged hash header cannot grant permission to overwrite the body.
    return hashed is None or hashed[1] != _digest(body)


def _ours(current: str, text: str) -> bool:
    """Whether blueprint may overwrite an unedited render or adopt an exact, headerless copy."""
    body = text.partition("\n")[2]
    return (current.startswith(HEADER) and not _edited(current)) or current in {body, _LEGACY_HEADER + body}


def _require_legacy_reconciled(repo: Path, texts: dict[str, str], paths: set[str]) -> None:
    for path in sorted(paths):
        current = _read_doc(repo, path)
        if current is None or not current.startswith(_LEGACY_HEADER):
            continue
        if path in texts and _ours(current, texts[path]):
            continue
        message = f"cannot write agent doc {path}: {_LEGACY_DRIFT}"
        raise ModuleNotFoundError(message, path=path)


def preflight(repo: Path) -> tuple[dict[str, str], dict[str, list[str]]]:
    """Validate every planned agent-doc write and removal before anything is written."""
    if not agents_block.on(repo):
        return {}, {}
    texts, missing = rendered(repo)
    stale = _unlinked(repo, set(texts) | set(missing))
    _require_legacy_reconciled(repo, texts, set(texts) | set(missing) | set(stale))
    for path, text in texts.items():
        current = _read_doc(repo, path)
        if current is None or (current != text and _ours(current, text)):
            require_writable(repo, path)
    for path, edited in stale.items():
        if not edited:
            require_removable(repo, path)
    return texts, missing


def drift(repo: Path) -> list[str]:
    """One line per docs/agents file that differs from what renders, lacks a value, is hand-written, or is stale."""
    if not agents_block.on(repo):
        return []
    try:
        texts, missing = rendered(repo)
        stale = _unlinked(repo, set(texts) | set(missing))
    except ModuleNotFoundError as exc:
        return [str(exc)]
    found = [f"{path}: set `{key}` under [agents] in {STATE_FILE}" for path, keys in missing.items() for key in keys]
    for path, text in texts.items():
        try:
            current = _read_doc(repo, path)
        except ModuleNotFoundError as exc:
            found.append(str(exc))
            continue
        if current is None:
            found.append(f"{path}: missing")
        elif current != text:
            if current.startswith(_LEGACY_HEADER) and not _ours(current, text):
                why = _LEGACY_DRIFT
            else:
                why = "outdated: run blueprint gate render" if _ours(current, text) else _EDITED if _edited(current) else HAND_WRITTEN
            found.append(f"{path}: {why}")
    for path, edited in stale.items():
        current = _read_doc(repo, path)
        why = _LEGACY_DRIFT if current and current.startswith(_LEGACY_HEADER) else _EDITED if edited else "no longer rendered"
        found.append(f"{path}: {why}")
    return found


def write(repo: Path) -> list[str]:
    """Write each renderable doc that is missing or rendered before, remove stale ones; return what changed."""
    if not agents_block.on(repo):
        return []
    texts, missing = preflight(repo)
    stale = _unlinked(repo, set(texts) | set(missing))
    changed: list[str] = []
    for path, text in texts.items():
        target = repo / path
        current = _read_doc(repo, path)
        if current is not None and (current == text or not _ours(current, text)):
            continue
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(text, encoding="utf-8")
        except OSError as exc:
            raise _failure(path, "write", exc) from exc
        changed.append(path)
    for path, edited in stale.items():
        if edited:
            continue
        current = _read_doc(repo, path)
        if current is None or not current.startswith(HEADER) or _edited(current):
            continue
        try:
            (repo / path).unlink(missing_ok=True)
        except OSError as exc:
            raise _failure(path, "remove", exc) from exc
        changed.append(f"{path} (removed)")
    return changed
