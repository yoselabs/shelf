from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum


class Trust(StrEnum):
    PROPOSED = "proposed"
    OWNED = "owned"


class Remedy(StrEnum):
    OWNER = "owner"
    MECHANICAL = "mechanical"
    AGENT = "agent"


@dataclass(frozen=True, slots=True)
class Task:
    id: str
    title: str
    why: str = ""
    touches: tuple[str, ...] = ()
    acceptance: tuple[str, ...] = ()
    decisions: tuple[str, ...] = ()
    open_questions: tuple[str, ...] = ()
    trust: Trust = Trust.PROPOSED
    status: str = "open"
    labels: tuple[str, ...] = ()
    body: str = ""


@dataclass(frozen=True, slots=True)
class Finding:
    task: str
    repo: str
    rule: str
    remedy: Remedy
    why: str
    fix: str = ""
