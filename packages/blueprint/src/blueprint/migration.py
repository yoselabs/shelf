"""A complete migration proposal, independent of its audit verdicts and rendered views.

The digest binds device/inode identity and is valid only for the checkout that produced it.
"""

from __future__ import annotations

import hashlib
import json
import unicodedata
from dataclasses import asdict, dataclass, field
from pathlib import Path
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
        if not isinstance(self.requires_approval, bool):
            message = "requires_approval must be a bool"
            raise TypeError(message)
        if self.decision_id is None:
            message = "decision_id must not be None"
            raise ValueError(message)
        if not isinstance(self.decision_id, str):
            message = "decision_id must be a string"
            raise TypeError(message)
        if self.kind not in ("file", "dependency", "runtime", "tool", "decision"):
            message = f"unknown kind: {self.kind!r}"
            raise ValueError(message)
        if self.status not in ("ready", "blocked", "informational"):
            message = f"unknown status: {self.status!r}"
            raise ValueError(message)
        changes = self.kind in ("file", "dependency", "tool") and self.before != self.after
        if (self.requires_approval or changes or self.status == "blocked") and not self.decision_id.strip():
            message = f"decision_id must be non-empty for entry {self.id!r}: {self.decision_id!r}"
            raise ValueError(message)


@dataclass(frozen=True)
class MigrationPlan:
    """The audit and proposals, bound to target, scope, ordered entries and original file bytes."""

    run: Run
    target: str
    projects: tuple[str, ...]
    entries: Sequence[Entry]
    file_snapshots: tuple[tuple[str, bytes], ...] = ()
    file_identities: tuple[tuple[str, tuple[int, int, int]], ...] = ()
    policy: str = ""
    blockers: tuple[Entry, ...] = field(init=False)
    digest: str = field(init=False)

    def __post_init__(self) -> None:
        if not isinstance(self.projects, (list, tuple)) or not all(isinstance(project, str) for project in self.projects):
            message = "projects must be a tuple of strings"
            raise TypeError(message)
        object.__setattr__(self, "projects", tuple(self.projects))
        object.__setattr__(self, "entries", tuple(self.entries))
        object.__setattr__(self, "file_snapshots", tuple((path, data) for path, data in self.file_snapshots))
        object.__setattr__(self, "file_identities", tuple((path, tuple(identity)) for path, identity in self.file_identities))
        self._validate_snapshot_keys()
        object.__setattr__(self, "blockers", tuple(entry for entry in self.entries if entry.status == "blocked"))
        payload: dict[str, object] = {
            "target": self.target,
            "projects": self.projects,
            "entries": [asdict(entry) for entry in self.entries],
        }
        if self.file_snapshots:
            payload["file_snapshots"] = [(path, data.hex()) for path, data in self.file_snapshots]
        # file_identities are not in the digest: they guard one run against a swapped file (migration_apply), they never name the plan.
        if self.policy:
            payload["policy"] = self.policy
        canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
        object.__setattr__(self, "digest", hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:16])

    def _validate_snapshot_keys(self) -> None:
        snapshots = [path for path, _ in self.file_snapshots]
        identities = [path for path, _ in self.file_identities]
        for label, paths in (("snapshot", snapshots), ("identity", identities)):
            keys = [unicodedata.normalize("NFC", Path(path).as_posix()).casefold() for path in paths]
            if len(set(keys)) != len(keys):
                message = f"duplicate file {label} paths"
                raise ValueError(message)
        if set(snapshots) != set(identities):
            message = "file identity keys must match snapshot keys"
            raise ValueError(message)
