from __future__ import annotations

import fcntl
import os
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path
from typing import TYPE_CHECKING

import stream_proc

if TYPE_CHECKING:
    from collections.abc import Generator

GATE_PREFIX = "blueprint-gate-"
SNAPSHOT_PREFIX = "blueprint-snapshot-"
CLONE_PREFIX = "blueprint-clone-"
OWNER = ".owner"
UNOWNED_AFTER = 86400.0
_TRASH = "blueprint-trash-"
_DELETE = '{ chmod -R u+rwX "$@"; rm -rf "$@"; } </dev/null >/dev/null 2>&1 &'


def _trash(parent: Path) -> list[str]:
    return [str(path) for path in sorted(parent.glob(f"{_TRASH}*")) if path.is_dir() and not path.is_symlink()]


def _delete_apart(paths: list[str]) -> None:
    quiet = subprocess.DEVNULL
    command = ["/bin/sh", "-c", _DELETE, "sh", *paths]
    stream_proc.completed(command, stdin=quiet, stdout=quiet, stderr=quiet, start_new_session=True, check=False, timeout=60)


def _lock_of(root: Path) -> Path:
    return root.with_name(root.name + OWNER)


def _claim(root: Path) -> int:
    pending = root.with_name(root.name + OWNER + ".new")
    held = os.open(pending, os.O_WRONLY | os.O_CREAT, 0o600)
    fcntl.flock(held, fcntl.LOCK_EX)
    pending.rename(_lock_of(root))
    return held


def _open_lock(root: Path) -> int | FileNotFoundError:
    try:
        return os.open(_lock_of(root), os.O_WRONLY)
    except FileNotFoundError as unmarked:
        return unmarked


def _abandoned(root: Path, now: float) -> bool | BlockingIOError:
    probe = _open_lock(root)
    if isinstance(probe, FileNotFoundError):
        return now - root.stat().st_mtime > UNOWNED_AFTER
    try:
        fcntl.flock(probe, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError as held:
        return held
    finally:
        os.close(probe)
    return True


def _discard(root: Path) -> None:
    root.rename(root.with_name(_TRASH + root.name))
    _lock_of(root).unlink(missing_ok=True)


def _sweep(parent: Path) -> None:
    now = time.time()
    for prefix in (GATE_PREFIX, SNAPSHOT_PREFIX, CLONE_PREFIX):
        for root in sorted(parent.glob(f"{prefix}*")):
            try:
                if root.is_dir() and not root.is_symlink() and _abandoned(root, now) is True:
                    _discard(root)
            except OSError as error:
                sys.stderr.write(f"blueprint: left {root} in place: {error}\n")


@contextmanager
def scratch_root(prefix: str = GATE_PREFIX, *, home: Path | None = None) -> Generator[str]:
    temp = Path(tempfile.gettempdir())
    disk = None if home is None else home / ".cache" / "blueprint-scratch"
    parents = [temp] if disk is None else [temp, disk]
    for parent in parents:
        _sweep(parent)
    bulk = prefix in {CLONE_PREFIX, SNAPSHOT_PREFIX}
    parent = disk if disk is not None and bulk and temp == Path("/", "tmp") else temp
    parent.mkdir(parents=True, exist_ok=True)
    root = Path(tempfile.mkdtemp(prefix=prefix, dir=parent))
    held = _claim(root)
    try:
        yield str(root)
    finally:
        try:
            _discard(root)
        finally:
            os.close(held)
        if found := [path for parent in parents for path in _trash(parent)]:
            _delete_apart(found)
