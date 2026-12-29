from __future__ import annotations

import importlib
from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Callable

    from blueprint.fix import Fix
    from blueprint.model_types import Context, Finding, Profile, Sub


@dataclass(frozen=True)
class Check:
    id: str
    concern: str
    statement: str
    run: Callable[[Context], Finding | list[Sub]]
    version: int = 1
    audit_only: bool = False
    applies: Callable[[Profile], bool] = lambda _profile: True
    layer: str = "generic"
    fix: Callable[[Context], Fix | None] | str | None = None
    fix_rows: tuple[str, ...] = ()
    applies_when: str = ""


SEALED = frozenset({"layout.exceptions-confirmed", "stack.inline-escapes", "stack.comments-banned"})

REGISTRY: list[Check] = []


def fix_of(row_id: str) -> Callable[[Context], Fix | None] | None:
    named = next((c.fix for c in REGISTRY if c.fix is not None and (c.id == row_id or row_id in c.fix_rows)), None)
    if isinstance(named, str):
        module, _, function = named.partition(":")
        named = getattr(importlib.import_module(module), function)
    return named


def check(
    id: str,  # noqa: A002
    statement: str,
    *,
    version: int = 1,
    audit_only: bool = False,
    applies: Callable[[Profile], bool] = lambda _profile: True,
    applies_when: str = "",
    layer: str = "generic",
    fix: Callable[[Context], Fix | None] | str | None = None,
) -> Callable[[Callable[[Context], Finding]], Callable[[Context], Finding]]:

    def register(fn: Callable[[Context], Finding]) -> Callable[[Context], Finding]:
        concern = id.split(".", 1)[0]
        REGISTRY.append(
            Check(
                id=id,
                concern=concern,
                statement=statement,
                run=fn,
                version=version,
                audit_only=audit_only,
                applies=applies,
                applies_when=applies_when,
                layer=layer,
                fix=fix,
            )
        )
        return fn

    return register


def check_each(
    id: str,  # noqa: A002
    statement: str,
    *,
    version: int = 1,
    audit_only: bool = False,
    applies: Callable[[Profile], bool] = lambda _profile: True,
    applies_when: str = "",
    layer: str = "generic",
    fix: Callable[[Context], Fix | None] | str | None = None,
    fix_rows: tuple[str, ...] = (),
) -> Callable[[Callable[[Context], list[Sub]]], Callable[[Context], list[Sub]]]:

    def register(fn: Callable[[Context], list[Sub]]) -> Callable[[Context], list[Sub]]:
        REGISTRY.append(
            Check(
                id=id,
                concern=id.split(".", 1)[0],
                statement=statement,
                run=fn,
                version=version,
                audit_only=audit_only,
                applies=applies,
                applies_when=applies_when,
                layer=layer,
                fix=fix,
                fix_rows=fix_rows,
            )
        )
        return fn

    return register
