from __future__ import annotations

import difflib
from dataclasses import dataclass


@dataclass(frozen=True)
class Table:
    id: str
    project: str
    text: str

    @property
    def key(self) -> tuple[str, str]:
        return self.id, self.project


@dataclass(frozen=True)
class Deletion:
    path: str
    before: bytes
    after: bytes
    tables: tuple[Table, ...]
    kind: str = "waiver"

    @property
    def ids(self) -> tuple[str, ...]:
        return tuple(table.id for table in self.tables)

    @property
    def steps(self) -> tuple[str, ...]:
        return tuple(f"delete unused {self.kind} {wid!r} from {self.path}" for wid in self.ids)

    @property
    def diff(self) -> str:
        return "\n".join(
            difflib.unified_diff(
                self.before.decode().splitlines(), self.after.decode().splitlines(), f"a/{self.path}", f"b/{self.path}", lineterm=""
            )
        )
