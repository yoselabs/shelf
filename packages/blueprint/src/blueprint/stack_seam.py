"""The Stack seam, layout and suffixes part (audit 2026-12-22, refactor R6): what a language tells the generic rows about itself.

A stack module (`concerns/<language>/<language>_layout.py`) fills `LAYOUTS[<language>]` with a `Stack` when it is imported; a row asks
`stack_for(name)` and never names a language. A new language is one module plus one line in `concerns/__init__.MODULES`; no row changes.
The table is filled by the stack modules, never by a function here, and a test that adds a stack removes it again.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Callable

    from blueprint.model import Context


@dataclass(frozen=True)
class Service:
    """One service the layout row judges: `path` is repo-relative ("." is the repo root), `files` are relative to it."""

    path: str
    files: tuple[str, ...]

    def at(self, rest: str) -> str:
        """`rest` (service-relative) as a repo-relative path."""
        return rest if self.path == "." else f"{self.path}/{rest}"


def _no_problems(_service: Service) -> list[str]:
    return []


def no_imports(_ctx: Context, _folder: str, _files: tuple[str, ...]) -> dict[str, list[str]]:
    """A stack with no reader of imports: its oversize folders get no grouping proposal."""
    return {}


def _never(_ctx: Context, _path: str) -> bool:
    return False


def _no_notes(_ctx: Context, _served: frozenset[str]) -> list[str]:
    return []


@dataclass(frozen=True)
class Stack:
    """A language as the layout row sees it.

    `profiles`: the detected stack names it answers to (`python-uv` and `python` are one language). `suffixes`: its code files, which
    count toward the folder and file caps; `sized`: the non-code files of its trade (stylesheets) that count too. `layout` names what
    is misplaced in a service; `standard` is the one phrase the remediation says of it ("" when the stack has no placement rule).
    `skips`: a path that is no service of this stack (a workspace root). `notes`: notices about this stack, given the paths served.
    `imports`: for one oversize folder (repo-relative, with its code files), module -> the siblings it imports; it feeds the advice only.
    """

    id: str
    profiles: tuple[str, ...]
    suffixes: tuple[str, ...]
    layout: Callable[[Service], list[str]] = _no_problems
    standard: str = ""
    sized: tuple[str, ...] = ()
    skips: Callable[[Context, str], bool] = _never
    notes: Callable[[Context, frozenset[str]], list[str]] = field(default=_no_notes)
    imports: Callable[[Context, str, tuple[str, ...]], dict[str, list[str]]] = field(default=no_imports)


LAYOUTS: dict[str, Stack] = {}


def stack_for(name: str) -> Stack | None:
    """The stack a detected stack name (`python-uv`, `node`) or a declared module stack belongs to; None when no module registered it."""
    return next((s for s in LAYOUTS.values() if name in s.profiles), None)


def sized_suffixes() -> frozenset[str]:
    """Every suffix any registered stack counts toward the caps: the cap is the same in every service."""
    return frozenset(suffix for s in LAYOUTS.values() for suffix in (*s.suffixes, *s.sized))
