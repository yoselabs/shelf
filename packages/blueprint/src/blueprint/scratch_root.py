from __future__ import annotations

import subprocess
import tempfile
from contextlib import contextmanager
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Generator

_LIVE = "blueprint-gate-"
_TRASH = "blueprint-trash-"
_DELETE = '{ chmod -R u+rwX "$@"; rm -rf "$@"; } </dev/null >/dev/null 2>&1 &'


def _trash(parent: Path) -> list[str]:
    return [str(path) for path in sorted(parent.glob(f"{_TRASH}*")) if path.is_dir() and not path.is_symlink()]


def _delete_apart(paths: list[str]) -> None:
    quiet = subprocess.DEVNULL
    command = ["/bin/sh", "-c", _DELETE, "sh", *paths]
    subprocess.run(command, stdin=quiet, stdout=quiet, stderr=quiet, start_new_session=True, check=False, timeout=60)


@contextmanager
def scratch_root() -> Generator[str]:
    root = Path(tempfile.mkdtemp(prefix=_LIVE))
    try:
        yield str(root)
    finally:
        root.rename(root.with_name(_TRASH + root.name))
        if found := _trash(root.parent):
            _delete_apart(found)
