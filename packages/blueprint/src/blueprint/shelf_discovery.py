"""Read-only shelf migration preflight using the running target release's policy maps.

Only pyproject.toml [tool.uv.sources] and its dependency declarations are read.
Traversal includes tests/testdata fixtures; hidden, generated and environment directories are skipped, with a depth cap of 32.
"""

from __future__ import annotations

import tomllib
from dataclasses import dataclass, replace
from pathlib import Path
from typing import TYPE_CHECKING

from blueprint import migration_snapshot, shelf_manifest_scan, shelf_snapshot, shelf_sources
from blueprint.model import toml_table
from blueprint.names import canonical_name
from blueprint.shelf_entries import NAME, direct_shelf_requirement, rename_proposals, requirement_entries, source_entries
from blueprint.shelf_manifest_scan import repository as _repository
from blueprint.shelf_refs import Manifest, Reference, shelf_url

if TYPE_CHECKING:
    from blueprint.migration import Entry

_WORKSPACE_KEYS = frozenset({"workspace", "marker", "extra", "group"})
_WORKSPACE_MODIFIERS = frozenset({"editable", "package", "dev-dependency"})
_REMOVAL_DECISION = "/shelf-removal"
_WORKSPACE_DECISION = "/shelf-workspace-source"


def _manifest_paths(repo: Path) -> tuple[list[Path], list[Entry]]:
    paths, problems = shelf_manifest_scan.manifest_paths(repo)
    errors: list[Entry] = []
    for path, reason in problems:
        file = path.relative_to(repo).as_posix()
        ref = Reference(file, file, "manifests", "", None)
        errors.append(ref.entry(None, reason, blocked=True, decision=True))
    return paths, errors


def _unusable_manifest(repo: Path, path: Path, ref: Reference, owner: str, known_names: set[str], *, reason: str) -> Manifest:
    raw = b""
    try:
        resolved = path.resolve()
        if not resolved.is_relative_to(repo.resolve()):
            entry = ref.entry(None, f"{reason}; points outside the repo; shelf use cannot be ruled out", blocked=True, decision=True)
            return Manifest(ref.project, owner, (), (entry,), frozenset())
        if resolved.is_file():
            with resolved.open("rb") as stream:
                raw = stream.read(shelf_manifest_scan.MAX_MANIFEST_BYTES + 1)
            if len(raw) > shelf_manifest_scan.MAX_MANIFEST_BYTES:
                reason = f"{reason}; {ref.file} too large: cannot rule out shelf use (limit {shelf_manifest_scan.MAX_MANIFEST_BYTES} bytes)"
                entry = ref.entry(None, reason, blocked=True, decision=True)
                return Manifest(ref.project, owner, (), (entry,), frozenset())
        # A dangling symlink has no bytes and therefore no shelf signal to block on.
    except (OSError, RuntimeError) as exc:
        reason = f"{reason}; cannot inspect raw manifest bytes: {exc}"
        entry = ref.entry(None, f"{reason}; shelf use cannot be ruled out", blocked=True, decision=True)
        return Manifest(ref.project, owner, (), (entry,), frozenset())
    try:
        text = raw.decode("utf-8")
        data = tomllib.loads(text)
    except (UnicodeError, tomllib.TOMLDecodeError) as exc:
        reason = f"{reason}; cannot classify manifest: {exc}"
        classified = None
    else:
        classified = _classify_manifest(repo, path, known_names, text, data, snapshot=None)
    shelf_use = classified is not None and _has_shelf_use(classified, known_names)
    entries = ()
    if shelf_use or shelf_manifest_scan.raw_shelf_signal(raw, known_names, repository=_repository(shelf_sources.canonical_url())):
        entries = (ref.entry(None, f"{reason}; shelf use in unusable manifest", blocked=True, decision=True),)
    return Manifest(ref.project, owner, (), entries, frozenset())


def _discovery_snapshot(repo: Path, path: Path) -> migration_snapshot.Snapshot:
    if path.is_symlink():
        message = "symlinked manifest"
        raise migration_snapshot.PrepareError(message)
    return migration_snapshot.read_snapshot(repo, path.relative_to(repo).as_posix())


def _workspace_manifest_members(repo: Path, path: Path, data: dict[str, object], ref: Reference, entries: list[Entry]) -> frozenset[str]:
    members: frozenset[str] = frozenset()
    try:
        members = frozenset(
            member.relative_to(repo).as_posix()
            for member in shelf_manifest_scan.workspace_members(path.parent, toml_table(data, "tool", "uv", "workspace"))
        )
    except (OSError, ValueError, TypeError) as exc:
        reason = f"cannot enumerate workspace members at {ref.project}: {exc}"
        entries.append(ref.entry(None, reason, blocked=True, decision=True))
    return members


def _read_manifest(repo: Path, path: Path, known_names: set[str]) -> Manifest:
    project = path.parent.relative_to(repo).as_posix()
    file = path.relative_to(repo).as_posix()
    ref = Reference(project, file, "", "", None)
    owner = shelf_manifest_scan.lock_owner(repo, path.parent)
    try:
        snapshot = _discovery_snapshot(repo, path)
        text = snapshot.data.decode("utf-8")
        data = tomllib.loads(text)
    except (OSError, UnicodeError, tomllib.TOMLDecodeError, migration_snapshot.PrepareError) as exc:
        reason = f"invalid TOML: {exc}" if isinstance(exc, tomllib.TOMLDecodeError) else str(exc)
        return _unusable_manifest(repo, path, ref, owner, known_names, reason=reason)
    return _classify_manifest(repo, path, known_names, text, data, snapshot=snapshot)


def _classify_manifest(
    repo: Path, path: Path, known_names: set[str], text: str, data: dict[str, object], *, snapshot: migration_snapshot.Snapshot | None
) -> Manifest:
    project = path.parent.relative_to(repo).as_posix()
    ref = Reference(project, path.relative_to(repo).as_posix(), "", "", None)
    owner = shelf_manifest_scan.lock_owner(repo, path.parent)
    references: list[Reference] = []
    entries: list[Entry] = []
    sources = toml_table(data, "tool", "uv").get("sources", {})
    workspace_names: set[str] = set()
    if not isinstance(sources, dict):
        invalid = replace(ref, selector="tool.uv.sources", before=str(sources))
        entries.append(invalid.entry(None, "tool.uv.sources must be a TOML table", blocked=True, decision=True))
    else:
        for name, value in sorted(sources.items()):
            if isinstance(value, dict) and value.get("workspace") is True:
                workspace_names.add(canonical_name(name))
                modifiers = value.keys() - _WORKSPACE_KEYS
                shelf_name = canonical_name(name) in known_names or canonical_name(name).startswith("any-")
                if modifiers and (not modifiers <= _WORKSPACE_MODIFIERS or shelf_name):
                    literal = shelf_manifest_scan.source_literal(text, name, value)
                    ambiguous = replace(ref, selector=f"tool.uv.sources.{name}", before=literal)
                    reason = "ambiguous source: workspace=true is combined with another source selector"
                    entry = ambiguous.entry(None, reason, blocked=True, decision=True)
                    entries.append(replace(entry, decision_id=f"{_WORKSPACE_DECISION}/{project}/{canonical_name(name)}"))
                continue
            selector = f"tool.uv.sources.{name}"
            tag = value.get("tag") if isinstance(value, dict) else None
            references.append(
                replace(
                    ref, selector=f"{selector}.tag", name=canonical_name(name), before=str(tag) if tag is not None else None, source=value
                )
            )
    for selector, requirement in shelf_manifest_scan.requirement_values(data):
        match = NAME.match(requirement)
        if match:
            name = canonical_name(match.group(1))
            references.append(replace(ref, selector=selector, name=name, before=requirement))
    members = _workspace_manifest_members(repo, path, data, ref, entries)
    workspace = toml_table(data, "tool", "uv", "workspace")
    exclusion_data: dict[str, object] = {"tool": {"uv": {"workspace": {"members": workspace.get("exclude", [])}}}}
    excluded = _workspace_manifest_members(repo, path, exclusion_data, ref, entries)
    return Manifest(
        project,
        owner,
        tuple(references),
        tuple(entries),
        frozenset(r.name for r in references) | workspace_names,
        frozenset(workspace_names),
        isinstance(toml_table(data, "tool", "uv").get("workspace"), dict),
        snapshot,
        members,
        excluded,
        raw_signal=shelf_manifest_scan.raw_shelf_signal(text.encode(), known_names, repository=_repository(shelf_sources.canonical_url())),
    )


def _owner(project: str, boundaries: set[str]) -> str:
    folder = Path(project)
    return next(parent.as_posix() for parent in (folder, *folder.parents) if parent.as_posix() in boundaries)


def _has_shelf_use(manifest: Manifest, known_names: set[str]) -> bool:
    return (
        bool(manifest.entries)
        or any(
            ref.name in known_names
            or ref.name.startswith("any-")
            or shelf_manifest_scan.source_signal(ref.source)
            or (ref.before is not None and direct_shelf_requirement(ref.before, known_names))
            for ref in manifest.references
        )
        or manifest.raw_signal
    )


def _nonmember(manifest: Manifest, root: Manifest, known_names: set[str]) -> Manifest:
    excluded = any(Path(manifest.project).is_relative_to(folder) for folder in root.excluded)
    if excluded or not _has_shelf_use(manifest, known_names):
        return manifest
    ref = Reference(manifest.project, f"{manifest.project}/pyproject.toml", "workspace", "", None)
    reason = f"nearest enclosing workspace {root.project} does not list {manifest.project}; ambiguous membership"
    return replace(manifest, entries=(*manifest.entries, ref.entry(None, reason, blocked=True, decision=True)))


def _scope_manifests(manifests: list[Manifest], boundaries: set[str], known_names: set[str]) -> list[Manifest]:
    roots = {manifest.project: manifest for manifest in manifests if manifest.workspace_root}
    result: list[Manifest] = []
    for original in manifests:
        manifest = original
        owner = _owner(manifest.project, boundaries)
        workspace_root = next(
            (roots[parent.as_posix()] for parent in Path(manifest.project).parents if parent.as_posix() in roots),
            None,
        )
        if workspace_root and manifest.project not in workspace_root.members:
            manifest = _nonmember(manifest, workspace_root, known_names)
            owner = manifest.project
            workspace_root = None
        local = workspace_root.workspace_names if workspace_root else frozenset()
        owner = workspace_root.project if workspace_root else owner
        boundaries.add(owner)
        overrides = {ref.name for ref in manifest.references if ref.selector.startswith("tool.uv.sources.")}
        workspace = set(local | manifest.workspace_names) - overrides
        references = tuple(
            ref
            for ref in manifest.references
            if ref.source is not None
            or ref.name not in workspace
            or (ref.before is not None and direct_shelf_requirement(ref.before, workspace))
        )
        result.append(replace(manifest, owner=owner, references=references, names=manifest.names | local))
    return result


def _proposals(manifest: Manifest, target_tag: str, *, mixed: bool, known_names: set[str], versions: dict[str, str]) -> list[Entry]:
    entries = list(manifest.entries)
    renames = {canonical_name(old): new for old, new in shelf_sources.renamed().items()}
    removals = {canonical_name(name): value for name, value in shelf_sources.removed().items()}
    for ref in manifest.references:
        if ref.name in removals:
            gone = removals[ref.name]
            reason = (
                f"{ref.name} was removed at {gone['at']} (use {gone['use']}); replacement suggestion does not authorize an API migration"
            )
            entry = ref.entry(None, reason, blocked=True, decision=True)
            entries.append(replace(entry, decision_id=f"{_REMOVAL_DECISION}/{manifest.project}/{ref.name}"))
            continue
        if ref.name in renames:
            continue
        if ref.selector.startswith("tool.uv.sources."):
            entries.extend(source_entries(ref, target_tag, mixed=mixed, known_names=known_names, versions=versions))
        elif ref.before and direct_shelf_requirement(ref.before, known_names):
            entries.extend(requirement_entries(ref, ref.before, target_tag, versions))
        elif ref.name in known_names and ref.selector.startswith("tool.uv.override-dependencies"):
            entries.append(ref.entry(None, "override-dependencies re-pins a shelf package", blocked=True, decision=True))
    for old, new in sorted(renames.items()):
        entries.extend(rename_proposals(manifest, old, new, target_tag, mixed=mixed, known_names=known_names, versions=versions))
    return entries


def _block_decisions(entries: list[Entry]) -> tuple[Entry, ...]:
    blockers: dict[str, Entry] = {}
    for entry in entries:
        if entry.status == "blocked":
            blockers.setdefault(entry.decision_id, entry)
    result: list[Entry] = []
    for entry in entries:
        blocker = blockers.get(entry.decision_id)
        if entry.status != "blocked" and blocker is not None:
            reason = f"{entry.reason}; blocked by {blocker.id}: {blocker.reason}"
            result.append(replace(entry, status="blocked", reason=reason))
        else:
            result.append(entry)
    return tuple(result)


@dataclass(frozen=True)
class Discovery:
    """Proposals plus the exact file bytes and identities parsed to produce them."""

    entries: tuple[Entry, ...]
    snapshots: tuple[migration_snapshot.Snapshot, ...]


def discover_snapshot(repo_root: Path, target_tag: str, versions: dict[str, str] | None = None) -> Discovery:
    """Discover shelf edits and blockers without writes, processes or network access.

    Run this from the reviewed target engine: its bundled rename/removal maps are authoritative.
    `target_tag` labels the proposed snapshot; this function never fetches policy from another release.
    `versions` is what that snapshot carries (package -> version); None reads this engine's own release inventory.
    """
    carried = shelf_snapshot.packaged_versions() if versions is None else versions
    removed = {canonical_name(name) for name in shelf_sources.removed()}
    policy_names = {canonical_name(name) for pair in shelf_sources.renamed().items() for name in pair} | removed
    policy_names.update(canonical_name(gone["use"]) for gone in shelf_sources.removed().values())
    paths, enumeration_errors = _manifest_paths(repo_root)
    manifests = [_read_manifest(repo_root, path, policy_names) for path in paths]
    boundaries = (
        {"."} | {manifest.owner for manifest in manifests} | {manifest.project for manifest in manifests if manifest.workspace_root}
    )
    manifests = _scope_manifests(manifests, boundaries, policy_names)
    # Walk errors still use raw lock boundaries: a member's leftover uv.lock can retain its own decision ID.
    # Assigning these to the workspace requires scoping cutoff subtrees, including exclusions and nonmembers.
    entries = [replace(entry, decision_id=f"{_owner(entry.project, boundaries)}/shelf-snapshot") for entry in enumeration_errors]
    tags: dict[str, set[str | None]] = {}
    source_names: dict[str, set[str]] = {}
    for manifest in manifests:
        for ref in manifest.references:
            if isinstance(ref.source, dict) and shelf_url(ref.source.get("git")):
                source_names.setdefault(manifest.owner, set()).add(ref.name)
                if ref.name not in removed and shelf_snapshot.per_package(ref.before) is None:
                    tags.setdefault(manifest.owner, set()).add(ref.before)
    for manifest in manifests:
        known = policy_names | source_names.get(manifest.owner, set())
        proposals = _proposals(manifest, target_tag, mixed=len(tags.get(manifest.owner, set())) > 1, known_names=known, versions=carried)
        entries.extend(
            entry
            if entry.decision_id.startswith((_REMOVAL_DECISION + "/", _WORKSPACE_DECISION + "/"))
            else replace(entry, decision_id=f"{manifest.owner}/shelf-snapshot")
            for entry in proposals
        )
    return Discovery(_block_decisions(entries), tuple(manifest.snapshot for manifest in manifests if manifest.snapshot is not None))


def discover(repo_root: Path, target_tag: str, versions: dict[str, str] | None = None) -> tuple[Entry, ...]:
    """Discover proposals; callers needing approval identity use discover_snapshot."""
    return discover_snapshot(repo_root, target_tag, versions).entries
