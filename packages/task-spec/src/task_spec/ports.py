from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from collections.abc import Iterable

    from task_spec.model import Task


class AskKind(StrEnum):
    APPROVE = "approve"
    ATTEST = "attest"
    DECIDE = "decide"
    FACT = "fact"
    REVIEW = "review"
    REWRITE = "rewrite"
    TRIAGE = "triage"
    SPLIT = "split"
    CONFLICT = "conflict"
    UNBLOCK = "unblock"
    RELEASE = "release"


@dataclass(frozen=True, slots=True)
class Ask:
    task: str
    kind: AskKind
    text: str


class TaskStore(Protocol):
    def get(self, task_id: str) -> Task | None: ...

    def all(self) -> Iterable[Task]: ...

    def save(self, task: Task) -> None: ...


class AttentionStore(Protocol):
    def ask(self, ask: Ask) -> None: ...

    def pending(self) -> Iterable[Ask]: ...

    def resolve(self, task_id: str, kind: AskKind) -> Ask | None: ...
