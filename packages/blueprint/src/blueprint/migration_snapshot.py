"""Stable manifest snapshots shared by discovery and approval preflight."""

from __future__ import annotations

import os
import stat
import tomllib
from contextlib import ExitStack
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from blueprint import shelf_sources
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


def unsupported_reason(entry: Entry, target: str, data: bytes) -> str | None:
    """Why an entry is not approvable (None when it is): only dependency source tag edits are; renames need a manual migration."""
    field = (
        entry.kind == "dependency"
        and entry.selector.startswith("tool.uv.sources.")
        and entry.selector.endswith(".tag")
        and entry.before is not None
        and entry.after == target
    )
    if not field:
        return "not a dependency source tag edit to the target tag"
    try:
        edits = edits_from_entries((entry,))
        source: object = tomllib.loads(data.decode("utf-8"))
        for part in edits[0].table:
            if not isinstance(source, dict):
                return f"source table {part!r} is not a table"
            source = source.get(part)
    except (PatchError, UnicodeError, tomllib.TOMLDecodeError) as error:
        return f"cannot read the source table: {error}"
    if isinstance(source, dict) and source.get("git") == shelf_sources.canonical_url():
        return None
    return "source is not the shelf git url"


def supports(entry: Entry, target: str, data: bytes) -> bool:
    """Whether the entry can be approved and patched."""
    return unsupported_reason(entry, target, data) is None
