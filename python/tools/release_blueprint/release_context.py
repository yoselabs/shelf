from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from tools.release_blueprint import release_records

type Run = Callable[[list[str], Path, Path], int]


class ReleaseStopError(Exception):
    pass


@dataclass(frozen=True)
class Release:
    repo: Path
    remote: str
    version: str
    run: Run
    record: release_records.ReleaseRecord = field(default_factory=release_records.ReleaseRecord, init=False)

    @property
    def tag(self) -> str:
        return f"blueprint-v{self.version}"
