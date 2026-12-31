from __future__ import annotations

from typing import TYPE_CHECKING

import stream_proc

from blueprint import comment_sources, docstring_consumption, toolchain
from blueprint.tools import floor_ruff

if TYPE_CHECKING:
    from pathlib import Path

_BATCH = 400
_TIMEOUT = 1800.0


def _cleanup_tool(repo: Path, argv: list[str]) -> None:
    stream_proc.completed(argv, cwd=repo, capture_output=True, check=False, timeout=_TIMEOUT)


def fix(repo: Path, files: list[str]) -> None:
    read = comment_sources.consumption(repo)
    ruff = [*toolchain.for_stack(floor_ruff.STACK).argv(floor_ruff.NAME, repo)]
    for at in range(0, len(files), _BATCH):
        batch = files[at : at + _BATCH]
        with docstring_consumption.preserve(repo, batch, read):
            _cleanup_tool(repo, [*ruff, "check", "--fix", *read.unfixable(batch), "--exit-zero", "--quiet", "--no-force-exclude", *batch])
            _cleanup_tool(repo, [*ruff, "format", "--no-force-exclude", "--quiet", *batch])
