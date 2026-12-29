from __future__ import annotations

import shlex
from dataclasses import dataclass

__all__ = ["Command", "Detection"]


@dataclass(frozen=True, slots=True)
class Command:
    argv: tuple[str, ...]
    source: str
    runner: str = ""

    @property
    def text(self) -> str:
        return shlex.join(self.argv)


@dataclass(frozen=True, slots=True)
class Detection:
    kinds: tuple[str, ...] = ()
    install: tuple[Command, ...] = ()
    build: Command | None = None
    test: Command | None = None
    others: tuple[tuple[str, Command], ...] = ()
    missing_tools: tuple[str, ...] = ()
    ci: tuple[str, ...] = ()
    notes: tuple[str, ...] = ()
    locked: bool = True
