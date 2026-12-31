from __future__ import annotations

import contextlib
import os
import signal
import subprocess
import tempfile
from dataclasses import dataclass
from typing import TYPE_CHECKING

from any_slot.model import Check

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path

__all__ = ["CommandPreparer"]

_TAIL = 4000


def run_group(argv: tuple[str, ...], cwd: Path, timeout_s: float, env: Mapping[str, str] | None) -> Check:
    if not argv:
        return Check(ok=True)
    with tempfile.TemporaryFile() as sink:
        try:
            child = subprocess.Popen(
                argv, cwd=cwd, stdout=sink, stderr=subprocess.STDOUT, start_new_session=True, env=None if env is None else dict(env)
            )
        except OSError as exc:
            return Check(ok=False, output=str(exc))
        timed_out = False
        try:
            code = child.wait(timeout=timeout_s)
        except subprocess.TimeoutExpired:
            timed_out = True
            code = -1
        with contextlib.suppress(ProcessLookupError, PermissionError):
            os.killpg(child.pid, signal.SIGKILL)
        child.wait()
        sink.seek(0)
        text = sink.read().decode("utf-8", errors="replace")[-_TAIL:]
    if timed_out:
        return Check(ok=False, output=f"timed out after {timeout_s:.0f}s\n{text}")
    return Check(ok=code == 0, output=text)


@dataclass(frozen=True, slots=True, kw_only=True)
class CommandPreparer:
    prepare_argv: tuple[str, ...] = ()
    ready_argv: tuple[str, ...] = ()
    inputs: tuple[str, ...] = ()
    prepare_timeout_s: float = 1800.0
    ready_timeout_s: float = 120.0
    probe: bool = True
    env: Mapping[str, str] | None = None

    def prepare(self, path: Path) -> Check:
        return run_group(self.prepare_argv, path, self.prepare_timeout_s, self.env)

    def ready(self, path: Path) -> Check:
        return run_group(self.ready_argv, path, self.ready_timeout_s, self.env)
