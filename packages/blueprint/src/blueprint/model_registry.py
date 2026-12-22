"""The checkpoint registry: `Check` and the decorators a concern module joins it by.

Split out of model.py (shelf-caap.2); `blueprint.model` re-exports it.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Callable

    from blueprint.model_types import Context, Finding, Profile, Sub


@dataclass(frozen=True)
class Check:
    """One checkpoint's script: `run` decides its verdict, or, for a multi-row check, one per `Sub`.

    `audit_only`: left out of the per-commit gate (`--gate` without `--audit`), because it is slow or reads
    state only the developer's own clone has (bd's database, installed hooks).
    """

    id: str
    concern: str
    statement: str
    run: Callable[[Context], Finding | list[Sub]]
    version: int = 1
    audit_only: bool = False
    applies: Callable[[Profile], bool] = lambda _profile: True
    layer: str = "generic"


REGISTRY: list[Check] = []


def check(
    id: str,  # noqa: A002 -- the checkpoint's own word for it
    statement: str,
    *,
    version: int = 1,
    audit_only: bool = False,
    applies: Callable[[Profile], bool] = lambda _profile: True,
    layer: str = "generic",
) -> Callable[[Callable[[Context], Finding]], Callable[[Context], Finding]]:
    """Register the decorated function as checkpoint `id` (`<concern>.<name>`)."""

    def register(fn: Callable[[Context], Finding]) -> Callable[[Context], Finding]:
        concern = id.split(".", 1)[0]
        REGISTRY.append(
            Check(id=id, concern=concern, statement=statement, run=fn, version=version, audit_only=audit_only, applies=applies, layer=layer)
        )
        return fn

    return register


def check_each(
    id: str,  # noqa: A002 -- the checkpoint family's own word for it
    statement: str,
    *,
    version: int = 1,
    audit_only: bool = False,
    applies: Callable[[Profile], bool] = lambda _profile: True,
    layer: str = "generic",
) -> Callable[[Callable[[Context], list[Sub]]], Callable[[Context], list[Sub]]]:
    """Register a function that emits several rows, each with its own concern and id (one per stack)."""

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
                layer=layer,
            )
        )
        return fn

    return register
