from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

Confidence = Literal["high", "low"]


@dataclass(frozen=True)
class Fact:
    claim: str
    where: str


@dataclass(frozen=True)
class Evidence:
    claim: str
    where: str
    confidence: Confidence


@dataclass(frozen=True)
class Judgement:
    claim: str
    decided_by: str
    reason: str
    where: str = ""
