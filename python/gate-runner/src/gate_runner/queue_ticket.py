from __future__ import annotations

from contextlib import contextmanager
from typing import TYPE_CHECKING

from atomic_io import atomic_write_json
from process_lock import ProcessLock, probe

if TYPE_CHECKING:
    from collections.abc import Generator, Mapping
    from pathlib import Path


def _remove(path: Path) -> None:
    try:
        path.unlink()
    except FileNotFoundError:
        return


@contextmanager
def publish(path: Path, row: Mapping[str, object]) -> Generator[None]:
    sidecar = path.with_suffix(".lock")
    lock = ProcessLock.acquire_exclusive(sidecar)
    try:
        atomic_write_json(path, {**row, "lock": True})
        yield
    finally:
        try:
            _remove(path)
        finally:
            lock.release()
        _remove(sidecar)


def lock_held(path: Path) -> bool:
    sidecar = path.with_suffix(".lock")
    try:
        held = probe(sidecar).held
    except OSError:
        return True
    if not held:
        _remove(path)
        _remove(sidecar)
    return held
