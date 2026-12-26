from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pathlib import Path

    from git_porcelain.api_results import Sha


class WorktreeProblem(StrEnum):
    UNBORN = "unborn"
    BRANCH = "branch"
    HEAD_MOVED = "head_moved"
    DIRTY = "dirty"


@dataclass(frozen=True)
class Checkout:
    head: Sha | None
    branch: str | None
    dirty: bool
    gitdir: Path

    def problem(self, branch: str, at: str | None = None) -> WorktreeProblem | None:
        if self.head is None:
            return WorktreeProblem.UNBORN
        if self.branch != branch:
            return WorktreeProblem.BRANCH
        if at is not None and self.head != at:
            return WorktreeProblem.HEAD_MOVED
        return WorktreeProblem.DIRTY if self.dirty else None


@dataclass(frozen=True)
class Redirected:
    reason: str


@dataclass(frozen=True)
class NotListed:
    pass
