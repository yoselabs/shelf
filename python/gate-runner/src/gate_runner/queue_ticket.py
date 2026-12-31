from __future__ import annotations

from contextlib import contextmanager
from typing import TYPE_CHECKING

from atomic_io import atomic_write_json
from process_lock import ProcessLock, probe

if TYPE_CHECKING:
    from collections.abc import Generator, Mapping
    from pathlib import Path


@contextmanager
def publish(path: Path, row: Mapping[str, object]) -> Generator[None]:
    sidecar = path.with_suffix(".lock")
    lock = ProcessLock.acquire_exclusive(sidecar)
    try:
        atomic_write_json(path, {**row, "lock": True})
        yield
    finally:
        try:
            path.unlink(missing_ok=True)
        finally:
            lock.release()
        sidecar.unlink(missing_ok=True)


def lock_held(path: Path) -> bool:
    sidecar = path.with_suffix(".lock")
    try:
        held = probe(sidecar).held
    except OSError:
        return True
    if not held:
        path.unlink(missing_ok=True)
        sidecar.unlink(missing_ok=True)
    return held
