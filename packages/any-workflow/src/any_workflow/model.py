from __future__ import annotations

from dataclasses import dataclass
from typing import NoReturn

__all__ = ["Defaults", "Node", "Retry", "Workflow", "WorkflowError", "fail"]


class WorkflowError(Exception):
    def __init__(self, where: str, why: str) -> None:
        super().__init__(f"{where}: {why}")
        self.where = where
        self.why = why


@dataclass(frozen=True, slots=True)
class Retry:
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
    name: str
    version: int
    defaults: Defaults
    requires: tuple[tuple[str, str, str], ...]
    nodes: tuple[Node, ...]
    digest: str


def fail(where: str, why: str) -> NoReturn:
    raise WorkflowError(where, why)
