from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

import stream_proc

from any_slot.model import Check

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path

__all__ = ["CommandPreparer"]

_TAIL = 4000


def run_group(argv: tuple[str, ...], cwd: Path, timeout_s: float, env: Mapping[str, str] | None) -> Check:
    if not argv:
        return Check(ok=True)
    lines: list[str] = []
    try:
        result = stream_proc.run(argv, cwd=cwd, env=env, on_stdout=lines.append, on_stderr=lines.append, timeout=timeout_s)
    except OSError as exc:
        return Check(ok=False, output=str(exc))
    for row in [row for row in stream_proc.table().values() if row.pgid == result.pgid]:
        stream_proc.stop_pid(row.pid, row.start)
    text = "".join(lines)[-_TAIL:]
    if result.exec_errno is not None:
        return Check(ok=False, output=f"could not start {argv[0]}: errno {result.exec_errno}")
    if result.timed_out is not None:
        return Check(ok=False, output=f"timed out after {timeout_s:.0f}s\n{text}")
    return Check(ok=result.returncode == 0, output=text)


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
