from __future__ import annotations

import json
from dataclasses import replace
from typing import TYPE_CHECKING

from blueprint import import_survey, release_impact, rename_edits, report, shelf_discovery, shelf_sources
from blueprint.migration import Entry, MigrationPlan
from blueprint.migration_snapshot import supports
from blueprint.model import FixedBy
from blueprint.names import canonical_name

if TYPE_CHECKING:
    from pathlib import Path

    from blueprint.runner import Row, Run

_KINDS = (FixedBy.AUTO, FixedBy.AGENT, FixedBy.OWNER)


def _layer_rank(row: Row) -> int:
    order = list(report.LAYER_TITLES)
    return order.index(row.layer) if row.layer in order else len(order)


def groups(run: Run) -> dict[FixedBy, list[Row]]:
    bad = sorted((r for r in run.rows if r.verdict.is_bad), key=lambda r: (_layer_rank(r), r.concern, r.id))
    return {kind: [r for r in bad if r.fixed_by is kind] for kind in _KINDS}


def build(
    run: Run,
    entries: list[Entry] | None = None,
    *,
    target: str | None = None,
    projects: tuple[str, ...] | None = None,
    repo: Path | None = None,
) -> MigrationPlan:
    scope = projects if projects is not None else tuple(sorted({folder for _, folder in run.profile.stack_folders})) or (".",)
    tag = target if target is not None else shelf_sources.snapshot_tag()
    discovered = shelf_discovery.discover_snapshot(repo, tag) if repo is not None else None
    if entries is not None:
        proposed = list(entries)
    elif discovered is not None:
        proposed = list(discovered.entries)
    else:
        message = "discovery requires a repository"
        raise TypeError(message)
    snapshots = tuple((snapshot.file, snapshot.data) for snapshot in discovered.snapshots) if discovered is not None else ()
    identities = tuple((snapshot.file, snapshot.identity) for snapshot in discovered.snapshots) if discovered is not None else ()
    if discovered is not None:
        proposed = _scoped_entries(proposed, scope)
        proposed = [
            replace(entry, status="blocked", reason=f"{entry.reason}; needs_manual: unsupported edit; step: {_manual_step(entry)}")
            if entry.status == "ready" and not supports(entry, tag, dict(snapshots).get(entry.file, b""))
            else entry
            for entry in proposed
        ]
        if repo is not None:
            proposed = _wait_for_import_edits(proposed, repo)
        blocked = {entry.decision_id for entry in proposed if entry.status == "blocked"}
        proposed = [
            replace(entry, status="blocked", reason=f"{entry.reason}; blocked by unresolved decision {entry.decision_id}")
            if entry.status == "ready" and entry.decision_id in blocked
            else entry
            for entry in proposed
        ]
        if proposed and repo is not None:
            proposed.extend(release_impact.entries(repo, scope))
    policy = (
        json.dumps(
            {
                "url": shelf_sources.canonical_url(),
                "renamed": shelf_sources.renamed(),
                "renamed_imports": shelf_sources.renamed_imports(),
                "removed": shelf_sources.removed(),
            },
            sort_keys=True,
        )
        if discovered is not None
        else ""
    )
    return MigrationPlan(run, tag, scope, tuple(proposed), snapshots, identities, policy)


def _manual_step(entry: Entry) -> str:
    return f"edit {entry.selector} in {entry.file} from {entry.before!r} to {entry.after!r}, then rerun bare `blueprint`"


def _wait_for_import_edits(entries: list[Entry], repo: Path) -> list[Entry]:
    moved = {canonical_name(old): modules for old, modules in shelf_sources.renamed_imports().items()}
    renames = [e for e in entries if e.status == "ready" and rename_edits.old_package(e) in moved]
    wanted = {(e.project, tuple(moved[rename_edits.old_package(e) or ""].items())) for e in renames}
    sites = (
        import_survey.by_hand(import_survey.scan(repo, [(folder, dict(modules)) for folder, modules in sorted(wanted)])) if renames else []
    )
    if not sites:
        return entries
    note = f"; step: edit these sites to the new module, then rerun bare `blueprint`: {'; '.join(sites)}"
    return [replace(e, status="blocked", reason=e.reason + note) if e == renames[0] else e for e in entries]


def _scoped_entries(entries: list[Entry], scope: tuple[str, ...]) -> list[Entry]:
    outside = {entry.decision_id for entry in entries if "." not in scope and entry.project not in scope}
    return [
        replace(entry, status="blocked", reason=f"{entry.reason}; decision spans projects outside the scope")
        if entry.decision_id in outside
        else entry
        for entry in entries
        if "." in scope or entry.project in scope
    ]
