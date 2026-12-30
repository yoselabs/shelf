from __future__ import annotations

from typing import TYPE_CHECKING

from blueprint import apply as row_apply
from blueprint import runner
from blueprint.concerns.beads import initial

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path


def write(repo: Path, env: Mapping[str, str], steps: list[str]) -> list[str]:
    if not initial.wanted(steps):
        return []
    planned = {row.id for row in runner.run(repo, env=dict(env)).rows if row.verdict.is_bad}
    written = initial.write(repo, env, steps)
    if written:
        for _ in range(2):
            rows = [row for row in runner.run(repo, env=dict(env)).rows if row.id not in planned]
            row_apply.write_files(repo, env, rows)
    return written
