"""A complete migration proposal, independent of its audit verdicts and rendered views."""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, field
from typing import TYPE_CHECKING, Literal

if TYPE_CHECKING:
    from collections.abc import Sequence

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

    def __post_init__(self) -> None:
        if self.kind not in ("file", "dependency", "runtime", "tool", "decision"):
            message = f"unknown kind: {self.kind!r}"
            raise ValueError(message)
        if self.status not in ("ready", "blocked", "informational"):
            message = f"unknown status: {self.status!r}"
            raise ValueError(message)
        changes = self.kind in ("file", "dependency", "tool") and self.before != self.after
        if (self.requires_approval or changes) and not self.decision_id.strip():
            message = f"decision_id must be non-empty for entry {self.id!r}: {self.decision_id!r}"
            raise ValueError(message)


@dataclass(frozen=True)
class MigrationPlan:
    """The audit and proposals, bound to target, scope, ordered entries and original file bytes."""

    run: Run
    target: str
    projects: Sequence[str]
    entries: Sequence[Entry]
    file_snapshots: tuple[tuple[str, bytes], ...] = ()
    file_identities: tuple[tuple[str, tuple[int, int, int]], ...] = ()
    policy: str = ""
    blockers: tuple[Entry, ...] = field(init=False)
    digest: str = field(init=False)

    def __post_init__(self) -> None:
        object.__setattr__(self, "projects", tuple(self.projects))
        object.__setattr__(self, "entries", tuple(self.entries))
        object.__setattr__(self, "file_snapshots", tuple((path, data) for path, data in self.file_snapshots))
        object.__setattr__(self, "file_identities", tuple((path, tuple(identity)) for path, identity in self.file_identities))
        object.__setattr__(self, "blockers", tuple(entry for entry in self.entries if entry.status == "blocked"))
        payload: dict[str, object] = {
            "target": self.target,
            "projects": self.projects,
            "entries": [asdict(entry) for entry in self.entries],
        }
        if self.file_snapshots:
            payload["file_snapshots"] = [(path, data.hex()) for path, data in self.file_snapshots]
        if self.file_identities:
            payload["file_identities"] = self.file_identities
        if self.policy:
            payload["policy"] = self.policy
        canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
        object.__setattr__(self, "digest", hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:16])
