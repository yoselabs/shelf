"""Read-only approval preflight; publishing patches belongs to the upgrade command."""

from __future__ import annotations

import unicodedata
from pathlib import Path
from typing import TYPE_CHECKING

from blueprint import pin_blockers
from blueprint import plan as planning
from blueprint.migration_snapshot import PrepareError, read_snapshot, supports
from blueprint.snapshot_patch import PatchError, edits_from_entries, patch

if TYPE_CHECKING:
    from blueprint.migration import Entry, MigrationPlan


def _group(plan: MigrationPlan) -> dict[str, list[Entry]]:
    """Refuse any blocked, unresolved or unsupported entry; group the approvable ones by file."""
    grouped: dict[str, list[Entry]] = {}
    for entry in plan.entries:
        if entry.status == "blocked":
            raise PrepareError(pin_blockers.message(plan.entries))
        if entry.kind == "decision":
            message = f"unresolved decision {entry.decision_id}: {entry.reason}"
            raise PrepareError(message)
        if entry.status == "informational" and entry.kind == "runtime" and not entry.requires_approval:
            continue
        if entry.file not in dict(plan.file_snapshots):
            message = f"missing original file snapshot: {entry.file}"
            raise PrepareError(message)
        if (
            entry.status != "ready"
            or not entry.requires_approval
            or not supports(entry, plan.target, dict(plan.file_snapshots).get(entry.file, b""))
        ):
            message = f"unsupported edit {entry.id}: needs_manual migration"
            raise PrepareError(message)
        grouped.setdefault(entry.file, []).append(entry)
    return grouped


def _live_bytes(repo: Path, plan: MigrationPlan, files: set[str]) -> dict[str, bytes]:
    """The touched files as they are now, each equal to its planning-time snapshot."""
    originals = dict(plan.file_snapshots)
    keys = [unicodedata.normalize("NFC", Path(filename).as_posix()).casefold() for filename, _ in plan.file_snapshots]
    if len(set(keys)) != len(keys):
        message = "duplicate file snapshot paths"
        raise PrepareError(message)
    snapshots = {filename: read_snapshot(repo, filename) for filename in sorted(set(originals) | files)}
    identities = dict(plan.file_identities)
    for filename, snapshot in snapshots.items():
        if filename not in originals:
            message = f"missing original file snapshot: {filename}"
            raise PrepareError(message)
        if snapshot.data != originals[filename]:
            message = f"dirty migration file changed since planning: {filename}"
            raise PrepareError(message)
        if snapshot.identity != identities.get(filename):
            message = f"migration file identity changed since planning: {filename}"
            raise PrepareError(message)
    return {filename: snapshot.data for filename, snapshot in snapshots.items()}


def prepare_patch(repo: Path, plan: MigrationPlan, approved_digest: str) -> dict[str, str]:
    """Validate the entire approval and return lossless new texts, without writing any file.

    An edit that is not a tag move or one of the rename map's own edits (`rename_edits`), and an unresolved decision, prohibit the whole
    patch. Original bytes must have been captured at planning time for every touched file.
    This is a preflight, not a publication lock; the writer must revalidate before publishing.
    """
    if approved_digest != plan.digest:
        message = "stale migration digest: regenerate and approve the plan"
        raise PrepareError(message)
    current = _live_bytes(repo, plan, {entry.file for entry in plan.entries if entry.file})
    grouped = _group(plan)
    result: dict[str, str] = {}
    for filename, entries in grouped.items():
        try:
            result[filename] = patch(current[filename].decode("utf-8"), edits_from_entries(entries))
        except (PatchError, UnicodeError) as error:
            message = f"cannot prepare {filename}: {error}"
            raise PrepareError(message) from error
    rebuilt = planning.build(plan.run, repo=repo, target=plan.target, projects=tuple(plan.projects))
    if rebuilt.digest != approved_digest or approved_digest != plan.digest:
        message = "stale migration digest: regenerate and approve the plan"
        raise PrepareError(message)
    return result
