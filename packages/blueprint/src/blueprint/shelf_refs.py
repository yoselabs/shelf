"""The manifest references shelf discovery reads, and the entry each one proposes."""

from __future__ import annotations

from dataclasses import dataclass, field

from blueprint import migration_snapshot, shelf_sources
from blueprint.migration import Entry
from blueprint.shelf_manifest_scan import repository as _repository


def shelf_url(value: object) -> bool:
    return _repository(value) == _repository(shelf_sources.canonical_url())


@dataclass(frozen=True)
class Reference:
    project: str
    file: str
    selector: str
    name: str
    before: str | None
    source: object = None

    def entry(self, after: str | None, reason: str, *, blocked: bool, decision: bool) -> Entry:
        return Entry(
            id=f"{self.file}:{self.selector}:{'decision' if decision else 'dependency'}",
            project=self.project,
            kind="decision" if decision else "dependency",
            file=self.file,
            selector=self.selector,
            before=self.before,
            after=after,
            reason=reason,
            requires_approval=True,
            decision_id=f"{self.project}/shelf-snapshot",
            status="blocked" if blocked else "ready",
        )

    @property
    def source_key(self) -> str:
        return self.selector.removeprefix("tool.uv.sources.").removesuffix(".tag")


@dataclass(frozen=True)
class Manifest:
    project: str
    owner: str
    references: tuple[Reference, ...]
    entries: tuple[Entry, ...]
    names: frozenset[str]
    workspace_names: frozenset[str] = frozenset()
    workspace_root: bool = False
    snapshot: migration_snapshot.Snapshot | None = None
    members: frozenset[str] = frozenset()
    excluded: frozenset[str] = frozenset()
    raw_signal: bool = field(default=False, kw_only=True)
