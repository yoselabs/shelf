from __future__ import annotations

import difflib
from dataclasses import dataclass


@dataclass(frozen=True)
class Deletion:
    path: str
    before: bytes
    after: bytes
    ids: tuple[str, ...]

    @property
    def steps(self) -> tuple[str, ...]:
        return tuple(f"delete unused waiver {wid!r} from {self.path}" for wid in self.ids)

    @property
    def diff(self) -> str:
        return "\n".join(
            difflib.unified_diff(
                self.before.decode().splitlines(), self.after.decode().splitlines(), f"a/{self.path}", f"b/{self.path}", lineterm=""
            )
        )
