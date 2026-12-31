from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    from blueprint.model import Context


@dataclass(frozen=True)
class Service:
    path: str
    files: tuple[str, ...]

    def at(self, rest: str) -> str:
        return rest if self.path == "." else f"{self.path}/{rest}"


def _no_problems(_service: Service) -> list[str]:
    return []


def no_imports(_ctx: Context, _folder: str, _files: tuple[str, ...]) -> dict[str, list[str]]:
    return {}


def _never(_ctx: Context, _path: str) -> bool:
    return False


def _no_notes(_ctx: Context, _served: frozenset[str]) -> list[str]:
    return []


def _no_container_probe(_url: str) -> list[str]:
    return []


@dataclass(frozen=True)
class Stack:
    id: str
    profiles: tuple[str, ...]
    suffixes: tuple[str, ...]
    layout: Callable[[Service], list[str]] = _no_problems
    standard: str = ""
    sized: tuple[str, ...] = ()
    skips: Callable[[Context, str], bool] = _never
    notes: Callable[[Context, frozenset[str]], list[str]] = field(default=_no_notes)
    container_manifest: str = ""
    container: Callable[[Path, Path, str, str, Callable[[str], str]], tuple[str, str]] | None = None
    container_probe: Callable[[str], list[str]] = field(default=_no_container_probe)
    imports: Callable[[Context, str, tuple[str, ...]], dict[str, list[str]]] = field(default=no_imports)
    setup_venv: str = ""
    setup_pins: dict[str, str] = field(default_factory=dict, hash=False)
    setup_tools: tuple[str, ...] = ()


LAYOUTS: dict[str, Stack] = {}


def stack_for(name: str) -> Stack | None:
    return next((s for s in LAYOUTS.values() if name in s.profiles), None)


def sized_suffixes() -> frozenset[str]:
    return frozenset(suffix for s in LAYOUTS.values() for suffix in (*s.suffixes, *s.sized))
