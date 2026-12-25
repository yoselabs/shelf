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
    _write(path, data, fsync=fsync, mode=None)


def atomic_replace_bytes(path: Path, data: bytes, *, fsync: bool = True) -> None:
    _write(path, data, fsync=fsync, mode=_mode_for(path))


def atomic_write_text(path: Path, text: str, *, fsync: bool = True) -> None:
    atomic_write_bytes(path, text.encode("utf-8"), fsync=fsync)


def atomic_replace_text(path: Path, text: str, *, fsync: bool = True) -> None:
    atomic_replace_bytes(path, text.encode("utf-8"), fsync=fsync)


def atomic_write_json(path: Path, value: object, *, indent: int | None = None, sort_keys: bool = False, fsync: bool = True) -> None:
    atomic_write_text(path, _json_body(value, indent=indent, sort_keys=sort_keys), fsync=fsync)


def atomic_replace_json(path: Path, value: object, *, indent: int | None = None, sort_keys: bool = False, fsync: bool = True) -> None:
    atomic_replace_text(path, _json_body(value, indent=indent, sort_keys=sort_keys), fsync=fsync)


def _json_body(value: object, *, indent: int | None, sort_keys: bool) -> str:
    return json.dumps(value, indent=indent, sort_keys=sort_keys, ensure_ascii=False) + "\n"


def atomic_write_stream(path: Path, source: IO[bytes], *, fsync: bool = True, before_swap: Callable[[Path], None] | None = None) -> None:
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
    pass


class WriteOnceConflictError(AtomicIoError, FileExistsError):
    pass


class TooLargeError(AtomicIoError, ValueError):
    pass


def fsync_directory(directory: Path) -> None:
    descriptor = os.open(directory, os.O_RDONLY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def write_new_bytes(path: Path, data: bytes) -> None:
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
    write_new_bytes(path, text.encode("utf-8"))


def write_once_bytes(path: Path, data: bytes) -> bool:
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
    with path.open("rb") as stream:
        data = stream.read(cap + 1)
    if len(data) > cap:
        message = f"{path} exceeds {cap} bytes"
        raise TooLargeError(message)
    return data


def _mode_for(path: Path) -> int:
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
