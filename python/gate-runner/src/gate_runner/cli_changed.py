from __future__ import annotations

import sys
from typing import TYPE_CHECKING

from gate_runner import changed

if TYPE_CHECKING:
    from collections.abc import Sequence
    from pathlib import Path


def run_changed(repo: Path, patterns: list[str], configs: Sequence[str], *, skip: Sequence[str], scope: str) -> int:
    files = changed.select(repo, patterns, configs, skip=skip, scope=scope)
    sys.stdout.write("".join(f"{path}\0" for path in files))
    return 0
