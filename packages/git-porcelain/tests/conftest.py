"""A scenario tagged ``@real_only`` names a gap of FakeRepo (the feature says which); it runs on the real git only."""

from __future__ import annotations

import subprocess
from typing import TYPE_CHECKING

import pytest
import stream_proc
from stream_proc import Captured

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    gone = [
        item
        for item in items
        if item.get_closest_marker("real_only") is not None
        and getattr(getattr(item, "callspec", None), "params", {}).get("implementation") == "fake"
    ]
    if gone:
        config.hook.pytest_deselected(items=gone)
        items[:] = [item for item in items if item not in gone]


@pytest.fixture
def git_process(
    monkeypatch: pytest.MonkeyPatch,
) -> Callable[[Callable[..., subprocess.CompletedProcess[str] | subprocess.CompletedProcess[bytes]]], None]:
    """Install a fake git child for both runners: the repo runner (``stream_proc.capture``) and the path API
    (``subprocess.run``). The fake gets ``(argv, env=, timeout=, input=)`` and returns a ``CompletedProcess`` (text or
    bytes) or raises ``subprocess.TimeoutExpired``."""

    def install(process: Callable[..., subprocess.CompletedProcess[str] | subprocess.CompletedProcess[bytes]]) -> None:
        def capture(argv: Iterable[str], *, env: object = None, timeout: float, input: object = None, **_: object) -> Captured:  # noqa: A002
            try:
                done = process(list(argv), env=env, timeout=timeout, input=input)
            except subprocess.TimeoutExpired as exc:
                return Captured(124, exc.stdout or b"", exc.stderr or b"", 0.0, True)
            out, err = (x.encode() if isinstance(x, str) else x for x in (done.stdout, done.stderr))
            return Captured(done.returncode, out, err, 0.0, False)

        monkeypatch.setattr(subprocess, "run", process)
        monkeypatch.setattr(stream_proc, "capture", capture)

    return install
