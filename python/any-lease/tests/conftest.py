from __future__ import annotations

import subprocess
from typing import TYPE_CHECKING

import process_lock
import pytest

if TYPE_CHECKING:
    from collections.abc import Iterator


@pytest.fixture(autouse=True)
def _no_lease_outlives_its_test() -> Iterator[None]:
    before = process_lock.held()
    yield
    leaked = process_lock.held() - before
    assert not leaked, f"the test left these leases held: {sorted(str(p) for p in leaked)}"


@pytest.fixture(autouse=True)
def _reap_spawned_children(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    spawned: list[subprocess.Popen[bytes]] = []

    class TrackedPopen(subprocess.Popen):  # type: ignore[type-arg]
        def __init__(self, *args, **kwargs) -> None:
            super().__init__(*args, **kwargs)
            spawned.append(self)

    monkeypatch.setattr(subprocess, "Popen", TrackedPopen)
    yield
    for child in spawned:
        if child.poll() is None:
            child.kill()
        child.wait()
        for stream in (child.stdin, child.stdout, child.stderr):
            if stream is not None:
                stream.close()
