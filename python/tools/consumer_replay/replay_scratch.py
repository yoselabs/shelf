from __future__ import annotations

import fcntl
import os
import shutil
import tempfile
from contextlib import contextmanager
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Generator


def scratch_root() -> Path:
    cache = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache")
    root = Path(os.environ.get("SHELF_REPLAY_SCRATCH") or cache / "sr").expanduser().resolve()
    for parent in (root, *root.parents):
        if (parent / ".git").exists() or ((parent / "HEAD").is_file() and (parent / "objects").is_dir() and (parent / "refs").is_dir()):
            message = f"replay scratch root must be outside any repository: {root}"
            raise ValueError(message)
    root.mkdir(parents=True, exist_ok=True)
    return root


def _sweep(root: Path) -> None:
    for path in sorted(root.glob("r-*")):
        if path.is_symlink() or not path.is_dir():
            continue
        with (path / ".owner").open("a") as owner:
            try:
                fcntl.flock(owner, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                continue
            shutil.rmtree(path, ignore_errors=True)


@contextmanager
def scratch() -> Generator[str]:
    root = scratch_root()
    with (root / ".lock").open("a") as allocation:
        fcntl.flock(allocation, fcntl.LOCK_EX)
        _sweep(root)
        folder = tempfile.TemporaryDirectory(prefix="r-", dir=root)
        owner = (Path(folder.name) / ".owner").open("a")
        fcntl.flock(owner, fcntl.LOCK_EX)
    try:
        yield folder.name
    finally:
        try:
            with (root / ".lock").open("a") as allocation:
                fcntl.flock(allocation, fcntl.LOCK_EX)
                folder.cleanup()
        finally:
            owner.close()
