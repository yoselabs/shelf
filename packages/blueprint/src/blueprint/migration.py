"""A complete migration proposal, independent of its audit verdicts and rendered views."""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, field
from typing import TYPE_CHECKING, Literal

if TYPE_CHECKING:
    from blueprint.runner import Run


@dataclass(frozen=True)
class Entry:
    """One proposed change or consequence, linked to its explicit owner decision."""

    id: str
    project: str
    kind: Literal["file", "dependency", "runtime", "tool", "decision"]
    file: str
    selector: str
    before: str | None
    after: str | None
    reason: str
    requires_approval: bool
    decision_id: str
    status: Literal["ready", "blocked", "informational"]


@dataclass(frozen=True)
class MigrationPlan:
    """The audit and ordered proposals; digest binds target, project scope and every entry field."""

    run: Run
    target: str
    projects: tuple[str, ...]
    entries: tuple[Entry, ...]
    blockers: tuple[Entry, ...] = field(init=False)
    digest: str = field(init=False)

    def __post_init__(self) -> None:
        object.__setattr__(self, "blockers", tuple(entry for entry in self.entries if entry.status == "blocked"))
        payload = {"target": self.target, "projects": self.projects, "entries": [asdict(entry) for entry in self.entries]}
        canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
        object.__setattr__(self, "digest", hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:16])
