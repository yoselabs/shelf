"""Stable manifest snapshots shared by discovery and approval preflight."""

from __future__ import annotations

import os
import stat
import tomllib
from contextlib import ExitStack
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from blueprint import rename_edits, shelf_requirement, shelf_sources
from blueprint.errors import BlueprintError
from blueprint.shelf_manifest_scan import MAX_MANIFEST_BYTES
from blueprint.snapshot_patch import PatchError, edits_from_entries

if TYPE_CHECKING:
    from blueprint.migration import Entry


class PrepareError(BlueprintError, ValueError):
    """The whole migration cannot be prepared under this approval."""


@dataclass(frozen=True)
class Snapshot:
    """Bytes and filesystem identity obtained from the same opened regular file."""

    file: str
    data: bytes
    identity: tuple[int, int, int]


def _identity(info: os.stat_result) -> tuple[int, int, int]:
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        message = "migration file must be regular and must not be a hardlink"
        raise PrepareError(message)
    return info.st_dev, info.st_ino, info.st_nlink


def _read_opened(parent: int, name: str, filename: str) -> Snapshot:
    with ExitStack() as stack:
        descriptor = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent)
        stack.callback(os.close, descriptor)
        before = os.fstat(descriptor)
        identity = _identity(before)
        stream = stack.enter_context(os.fdopen(descriptor, "rb", closefd=False))
        limit = MAX_MANIFEST_BYTES if Path(filename).name == "pyproject.toml" else None
        data = stream.read(limit + 1 if limit is not None else -1)
        if limit is not None and len(data) > limit:
            message = f"manifest too large (limit {MAX_MANIFEST_BYTES} bytes): {filename}"
            raise PrepareError(message)
        after = os.fstat(stream.fileno())
        named = os.stat(name, dir_fd=parent, follow_symlinks=False)
        if (
            identity != _identity(after)
            or identity != _identity(named)
            or (before.st_size, before.st_mtime_ns, before.st_ctime_ns) != (after.st_size, after.st_mtime_ns, after.st_ctime_ns)
        ):
            message = f"migration file identity or bytes changed during read: {filename}"
            raise PrepareError(message)
    return Snapshot(filename, data, identity)


def read_snapshot(repo: Path, filename: str) -> Snapshot:
    """Read a regular repo-relative destination, refusing traversal and every symlink component."""
    relative = Path(filename)
    if not filename or relative.is_absolute() or ".." in relative.parts:
        message = f"unsafe migration path: {filename!r}"
        raise PrepareError(message)
    try:
        with ExitStack() as stack:
            parent = os.open(repo.resolve(), os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
            stack.callback(os.close, parent)
            for part in relative.parts[:-1]:
                info = os.stat(part, dir_fd=parent, follow_symlinks=False)
                if not stat.S_ISDIR(info.st_mode):
                    message = f"symlink or non-directory ancestor in migration path: {filename!r}"
                    raise PrepareError(message)
                parent = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent)
                stack.callback(os.close, parent)
            return _read_opened(parent, relative.name, filename)
    except OSError as error:
        message = f"cannot read migration path {filename!r}: {error}"
        raise PrepareError(message) from error


def _table_at(data: bytes, parts: tuple[str | int, ...]) -> object:
    node: object = tomllib.loads(data.decode("utf-8"))
    for part in parts:
        if isinstance(node, dict) and isinstance(part, str):
            node = node.get(part)
        elif isinstance(node, list) and isinstance(part, int) and part < len(node):
            node = node[part]
        else:
            return None
    return node


def _rename_reason(entry: Entry, found: str, data: bytes) -> str | None:
    """Why a rename edit of the map does not hold in this file (None when it does): the bytes it names are there, on a shelf source."""
    try:
        edit = edits_from_entries((entry,))[0]
        held = _table_at(data, edit.selector)
        source = None if found == "requirement" else _table_at(data, edit.selector[:4])
    except (PatchError, UnicodeError, tomllib.TOMLDecodeError) as error:
        return f"cannot read the manifest: {error}"
    if found == "key":
        held = entry.before if isinstance(held, dict) else None
    if held != entry.before:
        return f"the manifest no longer holds {entry.before!r} at {entry.selector}"
    if found != "requirement" and not (isinstance(source, dict) and source.get("git") == shelf_sources.canonical_url()):
        return "source is not the shelf git url"
    return None


def _tag_reason(entry: Entry, target: str, data: bytes) -> str | None:
    try:
        edits = edits_from_entries((entry,))
        held = _table_at(data, edits[0].table)
        if entry.kind != "dependency" or entry.before is None or entry.after is None:
            return "not a dependency source tag edit to the target tag"
        if isinstance(edits[0].key, int):
            moved = shelf_requirement.retag(entry.before, target).after
            found = _table_at(data, edits[0].selector)
            return None if moved == entry.after and found == entry.before else "not the shelf requirement move to the target tag"
    except (PatchError, UnicodeError, tomllib.TOMLDecodeError) as error:
        return f"cannot read the source table: {error}"
    field = entry.selector.startswith("tool.uv.sources.") and entry.selector.endswith(".tag") and entry.after == target
    if not field:
        return "not a dependency source tag edit to the target tag"
    if isinstance(held, dict) and held.get("git") == shelf_sources.canonical_url():
        return None
    return "source is not the shelf git url"


def unsupported_reason(entry: Entry, target: str, data: bytes) -> str | None:
    """Why an entry is not approvable (None when it is): shelf source tags, direct shelf requirements and the map's rename edits."""
    found = rename_edits.kind(entry)
    return _tag_reason(entry, target, data) if found is None else _rename_reason(entry, found, data)


def supports(entry: Entry, target: str, data: bytes) -> bool:
    """Whether the entry can be approved and patched."""
    return unsupported_reason(entry, target, data) is None
