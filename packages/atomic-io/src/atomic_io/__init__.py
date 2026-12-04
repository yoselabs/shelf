"""Atomic file write — write to a temp file in the same directory, optionally fsync, os.replace.

The rename is atomic on POSIX, so a crash or a concurrent reader never observes a
partially-written or truncated file, and a failure before the replace leaves any
pre-existing target untouched. The temp name is unique per call, so concurrent writers
(threads or processes) never share a temp file: the last replace wins whole.

Two families of three entry points share one core. ``atomic_write_bytes``, ``atomic_write_text`` and
``atomic_write_json`` leave the new file private (``0o600``); ``atomic_replace_*`` are the same but give the
new file the permission bits of the file it replaces. All take ``fsync`` (default on).
"""

from __future__ import annotations

import json
import os
import shutil
import stat
import tempfile
from pathlib import Path
from typing import IO, TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Callable


def atomic_write_bytes(path: Path, data: bytes, *, fsync: bool = True) -> None:
    """Atomically write ``data`` to ``path`` (tempfile + optional fsync + ``os.replace``).

    The new file is private to its owner: the temp file's own ``0o600``. To keep the permission
    bits of a file being replaced, use :func:`atomic_replace_bytes`.

    Args:
        path: The target. Missing parent directories are created.
        data: The exact bytes to store.
        fsync: Flush the temp file to disk before the replace (default). ``False`` keeps the
            atomic swap but not durability across power loss: right for a cache or a state
            file rewritten many times a second.
    """
    _write(path, data, fsync=fsync, mode=None)


def atomic_replace_bytes(path: Path, data: bytes, *, fsync: bool = True) -> None:
    """:func:`atomic_write_bytes` that gives the new file the permission bits of the file it replaces.

    With no file to replace the new one gets the process default (``0o666`` minus the umask).
    """
    _write(path, data, fsync=fsync, mode=_mode_for(path))


def atomic_write_text(path: Path, text: str, *, fsync: bool = True) -> None:
    r"""Atomically write ``text`` to ``path``; see :func:`atomic_write_bytes` for the options.

    Bytes on disk are exactly ``text.encode("utf-8")`` — no newline translation happens
    here. A caller reading the result back with Python's default text mode (e.g.
    ``path.read_text()``) will still see universal-newline translation applied on
    *read* (a lone ``\r`` becomes ``\n``); that is standard library behavior, not
    something this function does or can override.
    """
    atomic_write_bytes(path, text.encode("utf-8"), fsync=fsync)


def atomic_replace_text(path: Path, text: str, *, fsync: bool = True) -> None:
    """:func:`atomic_write_text` keeping the permission bits of the file replaced (:func:`atomic_replace_bytes`)."""
    atomic_replace_bytes(path, text.encode("utf-8"), fsync=fsync)


def atomic_write_json(path: Path, value: object, *, indent: int | None = None, sort_keys: bool = False, fsync: bool = True) -> None:
    """Atomically write ``value`` as JSON plus one trailing newline; options as :func:`atomic_write_bytes`.

    Non-ASCII text is written as is (UTF-8), never ``\\u``-escaped. A value ``json`` cannot
    encode raises ``TypeError`` before anything is touched, so the prior target survives.
    """
    atomic_write_text(path, _json_body(value, indent=indent, sort_keys=sort_keys), fsync=fsync)


def atomic_replace_json(path: Path, value: object, *, indent: int | None = None, sort_keys: bool = False, fsync: bool = True) -> None:
    """:func:`atomic_write_json` keeping the permission bits of the file replaced (:func:`atomic_replace_bytes`)."""
    atomic_replace_text(path, _json_body(value, indent=indent, sort_keys=sort_keys), fsync=fsync)


def _json_body(value: object, *, indent: int | None, sort_keys: bool) -> str:
    return json.dumps(value, indent=indent, sort_keys=sort_keys, ensure_ascii=False) + "\n"


def atomic_write_stream(path: Path, source: IO[bytes], *, fsync: bool = True, before_swap: Callable[[Path], None] | None = None) -> None:
    """Atomically write what ``source`` yields (to its end, in 1 MiB chunks) to ``path``; options as :func:`atomic_write_bytes`.

    ``before_swap`` runs on the finished temp file before the swap: an exception from it aborts the write, removes the temp file and
    leaves any prior target untouched. Use it to verify a download (size, hash) before it replaces anything.
    """
    _swap(path, lambda fh: shutil.copyfileobj(source, fh, 1 << 20), fsync=fsync, mode=None, before_swap=before_swap)


def _write(path: Path, data: bytes, *, fsync: bool, mode: int | None) -> None:
    _swap(path, lambda fh: fh.write(data), fsync=fsync, mode=mode, before_swap=None)


def _swap(
    path: Path, fill: Callable[[IO[bytes]], object], *, fsync: bool, mode: int | None, before_swap: Callable[[Path], None] | None
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as fh:
            _ = fill(fh)
            fh.flush()
            if mode is not None:
                os.fchmod(fh.fileno(), mode)
            if fsync:
                os.fsync(fh.fileno())
        if before_swap is not None:
            before_swap(Path(tmp))
        Path(tmp).replace(path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


class AtomicIoError(Exception):
    """Root of what this package refuses (OS errors still propagate as themselves)."""


class WriteOnceConflictError(AtomicIoError, FileExistsError):
    """The target exists with different bytes than a write-once write meant to store."""


class TooLargeError(AtomicIoError, ValueError):
    """A bounded read found more bytes than its cap."""


def fsync_directory(directory: Path) -> None:
    """Flush ``directory``'s entries (a rename, link or create inside it) to disk, so they survive power loss."""
    descriptor = os.open(directory, os.O_RDONLY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def write_new_bytes(path: Path, data: bytes) -> None:
    """Create ``path`` with ``data`` only if it does not exist; never overwrite. Raises ``FileExistsError`` if it does.

    Durable: the bytes go to a temp file, are fsynced, then hard-linked to ``path``, and the directory is fsynced. ``path`` appears
    whole or not at all (a crash mid-write never leaves a partial file that blocks every retry) and of two racing creators exactly
    one wins. Missing parent directories are created. The new file gets the process default permissions (``0o666`` minus the
    umask), fit for a file in a working tree. Needs a filesystem with hard links.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as fh:
            _ = fh.write(data)
            fh.flush()
            os.fchmod(fh.fileno(), _default_mode())
            os.fsync(fh.fileno())
        os.link(tmp, path)
    finally:
        Path(tmp).unlink(missing_ok=True)
    fsync_directory(path.parent)


def write_new_text(path: Path, text: str) -> None:
    """:func:`write_new_bytes` for ``text`` encoded as UTF-8."""
    write_new_bytes(path, text.encode("utf-8"))


def write_once_bytes(path: Path, data: bytes) -> bool:
    """Write-once with idempotent replay: create ``path`` with ``data`` and return ``True``; if it already holds exactly ``data``
    return ``False``; if it holds anything else raise :class:`WriteOnceConflictError` (a ``FileExistsError``). Durable and
    crash-safe as :func:`write_new_bytes`. For immutable artifacts and seals that a restarted writer may store again.
    """
    try:
        write_new_bytes(path, data)
    except FileExistsError:
        try:
            same = read_capped(path, len(data)) == data
        except TooLargeError:
            same = False
        if not same:
            message = f"{path} already holds different content"
            raise WriteOnceConflictError(message) from None
        return False
    return True


def read_capped(path: Path, cap: int) -> bytes:
    """Read ``path`` whole, reading at most ``cap + 1`` bytes; raise :class:`TooLargeError` if the file has more than ``cap`` bytes.

    Bounds memory against a file a stranger or a bug made huge. ``FileNotFoundError`` and other ``OSError`` propagate.
    """
    with path.open("rb") as stream:
        data = stream.read(cap + 1)
    if len(data) > cap:
        message = f"{path} exceeds {cap} bytes"
        raise TooLargeError(message)
    return data


def _mode_for(path: Path) -> int:
    """The permission bits of ``path``, or the process default when it does not exist."""
    try:
        return stat.S_IMODE(path.stat().st_mode)
    except FileNotFoundError:
        return _default_mode()


def _default_mode() -> int:
    umask = os.umask(0)
    _ = os.umask(umask)
    return 0o666 & ~umask


__all__ = [
    "AtomicIoError",
    "TooLargeError",
    "WriteOnceConflictError",
    "atomic_replace_bytes",
    "atomic_replace_json",
    "atomic_replace_text",
    "atomic_write_bytes",
    "atomic_write_json",
    "atomic_write_stream",
    "atomic_write_text",
    "fsync_directory",
    "read_capped",
    "write_new_bytes",
    "write_new_text",
    "write_once_bytes",
]
