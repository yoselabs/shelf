"""docs/agents/: every file the AGENTS.md block links, rendered whole by `blueprint gate render` (shelf-m9xf.2).

The text is the any-knowledge template; each `{{name}}` comes from `[agents]` in the repo's blueprint.toml. A rendered file starts with
`HEADER` with a body hash; edited bodies and files without the header are never overwritten. `render --check` names them until the
repo moves its own text to AGENTS.md (outside the markers) or to `[agents]`, and deletes them. Unedited, unlinked renders are removed.
Legacy headers are adopted only when their body matches; ambiguous legacy docs refuse the entire render before any writes.
"""

from __future__ import annotations

import os
import re
from errno import ELOOP
from typing import TYPE_CHECKING

from blueprint import agent_docs_manifest, agents_block, config, rendered_header, template
from blueprint.errors import BlueprintError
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


class UnwritableError(BlueprintError, ModuleNotFoundError):
    """A render target the process may not write or remove: a read-only checkout can still be judged, not changed."""


def _failure(path: str, action: str, exc: UnicodeDecodeError | OSError) -> ModuleNotFoundError:
    reason = "invalid UTF-8" if isinstance(exc, UnicodeDecodeError) else (exc.strerror or type(exc).__name__).lower()
    subject = f"agent doc {path}" if path.startswith(f"{template.FOLDER}/") else path
    return ModuleNotFoundError(f"cannot {action} {subject}: {reason}", path=path)


def _denied(path: str, action: str) -> UnwritableError:
    return UnwritableError(f"cannot {action} {path}: permission denied", path=path)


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
        raise _denied(path, "write")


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
        raise _denied(path, "remove")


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


def slots(repo: Path) -> set[str]:
    """The placeholders of linked templates, for config validation without reading unrelated templates."""
    if not agents_block.on(repo):
        return set()
    folder = require_templates(repo)
    return {key for name in names(repo) for key in _PLACEHOLDER.findall(agents_block.read_template(folder, f"agents/{name}.md"))}


def require_templates(repo: Path) -> Path:
    """Validate templates and stale docs before render or init can write anything."""
    return _checked(repo)[0]


def _checked(repo: Path) -> tuple[Path, list[str]]:
    """`require_templates`, and the linked doc names it read once: each `names` call is a full profile detection."""
    folder = template.require_templates(["agents-md-block.md", "agent-docs.toml"])
    retired = agent_docs_manifest.read(folder / "agent-docs.toml").retired
    path = repo / agents_block.FILE
    current = agents_block.region(agents_block.read_agents(repo), agents_block.BEGIN, agents_block.END) if path.is_file() else None
    # Only declared retirements may disappear from the old block; the new block always needs its templates.
    listed = names(repo)
    linked = set(listed) | (set(_LINK.findall(current or "")) - retired)
    folder = template.require_templates(f"agents/{name}.md" for name in linked)
    for name in sorted(linked):
        agents_block.read_template(folder, f"agents/{name}.md")
    known = {f"{template.FOLDER}/{name}.md" for name in listed}
    for doc in sorted(known):
        _read_doc(repo, doc)
    _unlinked(repo, known)
    return folder, listed


def rendered(repo: Path) -> tuple[dict[str, str], dict[str, list[str]]]:
    """`({path: text}, {path: missing keys})` for every linked doc; missing templates raise."""
    folder, listed = _checked(repo)
    given = values(repo)
    texts: dict[str, str] = {}
    missing: dict[str, list[str]] = {}
    for name in listed:
        body = agents_block.read_template(folder, f"agents/{name}.md")
        path = f"{template.FOLDER}/{name}.md"
        if lacking := [k for k in dict.fromkeys(_PLACEHOLDER.findall(body)) if k not in given]:
            missing[path] = lacking
            continue
        body = _PLACEHOLDER.sub(lambda m: given[m[1]], body)
        texts[path] = f"{HEADER} sha256={rendered_header.body_digest(body)}: never edit -->\n{body}"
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


def _edited(current: str) -> bool:
    if not current.startswith(HEADER):
        return False
    header, _, body = current.partition("\n")
    hashed = _HASH_HEADER.fullmatch(header)
    # A damaged hash header cannot grant permission to overwrite the body.
    return hashed is None or hashed[1] != rendered_header.body_digest(body)


def _ours(current: str, text: str) -> bool:
    """Whether blueprint may overwrite an unedited render or adopt an exact, headerless copy."""
    body = text.partition("\n")[2]
    return (current.startswith(HEADER) and not _edited(current)) or current in {body, _LEGACY_HEADER + body}


def _legacy_unreconciled(repo: Path, texts: dict[str, str], paths: set[str]) -> list[str]:
    """The docs among `paths` with a legacy header whose body is not exactly what renders: an edit cannot be told from an update."""
    found: list[str] = []
    for path in sorted(paths):
        current = _read_doc(repo, path)
        if current is None or not current.startswith(_LEGACY_HEADER):
            continue
        if path in texts and _ours(current, texts[path]):
            continue
        found.append(path)
    return found


def legacy_docs(repo: Path) -> list[str]:
    """Every agent doc `preflight` refuses for a legacy header (the plan reconciles them: delete, then render)."""
    if not agents_block.on(repo):
        return []
    texts, missing = rendered(repo)
    return _legacy_unreconciled(repo, texts, set(texts) | set(missing) | set(_unlinked(repo, set(texts) | set(missing))))


def _require_legacy_reconciled(repo: Path, texts: dict[str, str], paths: set[str]) -> None:
    if blocked := _legacy_unreconciled(repo, texts, paths):
        message = "".join(f"cannot write agent doc {path}: {_LEGACY_DRIFT}\n" for path in blocked).rstrip("\n")
        raise ModuleNotFoundError(message, path=blocked[0])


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
    for path in missing:
        current = _read_doc(repo, path)
        if current is not None and current.startswith(_LEGACY_HEADER):
            found.append(f"{path}: {_LEGACY_DRIFT}")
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


def write(repo: Path, taken: frozenset[str] = frozenset()) -> list[str]:
    """Write each renderable doc that is missing or rendered before, remove stale ones; return what changed.

    `taken`: docs the owner approved overwriting after reading that they were edited by hand (`blueprint apply --approve`).
    """
    if not agents_block.on(repo):
        return []
    texts, missing = preflight(repo)
    stale = _unlinked(repo, set(texts) | set(missing))
    changed: list[str] = []
    for path, text in texts.items():
        target = repo / path
        current = _read_doc(repo, path)
        if current is not None and (current == text or (path not in taken and not _ours(current, text))):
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
