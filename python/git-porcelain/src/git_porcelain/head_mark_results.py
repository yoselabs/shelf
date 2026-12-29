from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from git_porcelain.api_results import Sha


@dataclass(frozen=True)
class Marked:
    sha: Sha


@dataclass(frozen=True)
class Unmoved:
    pass
