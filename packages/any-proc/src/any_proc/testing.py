from __future__ import annotations

import atexit
import contextlib
import os
import shutil
import subprocess
import sys
import tempfile
from typing import Any, cast

from stream_proc import stop_tree

__all__ = ["Child", "kill_group", "runnable_tool", "start_child"]

_WATCHER = """
import os, signal, sys, time
owner, group = int(sys.argv[1]), int(sys.argv[2])
while os.getppid() == owner:
    try:
        os.killpg(group, 0)
    except ProcessLookupError:
        sys.exit(0)
    time.sleep(0.2)
for sig in (signal.SIGTERM, signal.SIGKILL):
    try:
        os.killpg(group, sig)
    except ProcessLookupError:
        sys.exit(0)
    time.sleep(2)
"""

Child = subprocess.Popen[bytes]

_live: list[Child] = []
_watchers: dict[int, subprocess.Popen[bytes]] = {}


def start_child(argv: list[str], **popen_kwargs: Any) -> Child:  # pyrefly: ignore[explicit-any]
    child = cast("Child", subprocess.Popen(argv, start_new_session=True, **popen_kwargs))
    _watchers[child.pid] = subprocess.Popen(
        [sys.executable, "-c", _WATCHER, str(os.getpid()), str(child.pid)],
        start_new_session=True,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    _live.append(child)
    return child


def kill_group(child: Child, *, grace: float = 10.0) -> None:
    stop_tree(child, grace=grace)
    for pipe in (child.stdin, child.stdout, child.stderr):
        if pipe is not None:
            pipe.close()
    if child in _live:
        _live.remove(child)
    if (watcher := _watchers.pop(child.pid, None)) is not None:
        with contextlib.suppress(subprocess.TimeoutExpired):
            watcher.wait(5)


def runnable_tool(name: str, *, timeout: float = 10.0) -> str | None:
    found = shutil.which(name)
    if found is None:
        return None
    with tempfile.TemporaryDirectory() as folder:
        try:
            started = subprocess.run([found, "--version"], cwd=folder, capture_output=True, timeout=timeout, check=False)
        except (subprocess.TimeoutExpired, OSError):
            return None
    return found if started.returncode == 0 else None


def _reap_all() -> None:
    while _live:
        kill_group(_live[0], grace=2.0)


atexit.register(_reap_all)
