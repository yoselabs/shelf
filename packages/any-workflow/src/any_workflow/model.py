"""The workflow as typed values: what a file means once it has been validated."""

from __future__ import annotations

from dataclasses import dataclass
from typing import NoReturn

__all__ = ["Defaults", "Node", "Retry", "Workflow", "WorkflowError", "fail"]


class WorkflowError(Exception):
    """The file is not a valid workflow; ``where`` is the path to the offending key."""

    def __init__(self, where: str, why: str) -> None:
        super().__init__(f"{where}: {why}")
        self.where = where
        self.why = why


@dataclass(frozen=True, slots=True)
class Retry:
    """On failure go back to the earlier node ``goto`` with the failure report, at most ``max`` times."""

    max: int
    goto: str
    feedback: str
    stop_if_same: bool


@dataclass(frozen=True, slots=True)
class Defaults:
    model: str
    budget_usd: float
    timeout_s: int
    max_attempts: int


@dataclass(frozen=True, slots=True)
class Node:
    """One node. ``kind`` is what it may decide, ``exec`` is how it runs (empty for ``ask``)."""

    id: str
    kind: str
    exec: str
    depends_on: tuple[str, ...]
    argv: tuple[str, ...]
    call: str
    skill: str
    prompt: str
    role: str
    model: str
    when: str
    foreach: str
    out: str
    timeout_s: int
    final: bool
    retry: Retry | None


@dataclass(frozen=True, slots=True)
class Workflow:
    """A validated workflow. ``digest`` is the identity of the file's content: the pin a run records."""

    name: str
    version: int
    defaults: Defaults
    requires: tuple[tuple[str, str, str], ...]
    nodes: tuple[Node, ...]
    digest: str


def fail(where: str, why: str) -> NoReturn:
    """Raise :class:`WorkflowError` for ``where``."""
    raise WorkflowError(where, why)
