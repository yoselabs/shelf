"""The one place a bd process starts. A runner is ``(argv, cwd) -> BdRun``; tests inject a scripted one."""

from __future__ import annotations

import subprocess
from collections.abc import Callable, Mapping
from dataclasses import dataclass

EXIT_PRECONDITION = 13  # bd: every failure was a stale --if-assignee/--if-status guard
EXIT_TIMEOUT = 124
EXIT_MISSING = 127
# bd's tracker-location overrides (bd 1.3.1 binary strings). BEADS_DIR beats the cwd, so an ambient one makes bd talk to another
# tracker than the one the caller pointed at; BEADS_DB and BD_DB changed nothing in an embedded tracker (measured) and go too.
LOCATION_OVERRIDES = frozenset({"BEADS_DIR", "BEADS_DB", "BD_DB"})


@dataclass(frozen=True)
class BdRun:
    code: int
    out: str
    err: str


Runner = Callable[[list[str], str | None], BdRun]


def subprocess_runner(argv: list[str], cwd: str | None, timeout: float | None = None, env: Mapping[str, str] | None = None) -> BdRun:
    """Run bd. With ``env`` the child gets exactly it minus bd's location overrides, so ``cwd`` decides the tracker; without it the
    child inherits the caller's process environment as is. A missing binary is code 127 and a timeout code 124, never an exception."""
    scrubbed = None if not env else {name: value for name, value in env.items() if name not in LOCATION_OVERRIDES}
    try:
        r = subprocess.run(
            argv,
            cwd=cwd,
            env=scrubbed,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",  # lossy-ok: display: bd output returned to the caller
            stdin=subprocess.DEVNULL,
            timeout=timeout,
            check=False,
        )
    except OSError as e:
        return BdRun(EXIT_MISSING, "", f"bd: {e}")
    except subprocess.TimeoutExpired:
        return BdRun(EXIT_TIMEOUT, "", f"bd: no answer in {timeout}s")
    return BdRun(r.returncode, r.stdout, r.stderr)
