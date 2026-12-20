"""Read-only shelf migration preflight using the running target release's policy maps.

Only pyproject.toml [tool.uv.sources] and its dependency declarations are read.
Traversal includes tests/testdata fixtures; hidden, generated and environment directories are skipped, with a depth cap of 32.
"""

from __future__ import annotations

import re
import tomllib
from dataclasses import dataclass, field, replace
from pathlib import Path

from blueprint import migration_snapshot, shelf_manifest_scan, shelf_requirement, shelf_sources
from blueprint.migration import Entry
from blueprint.model import toml_table
from blueprint.names import canonical_name
from blueprint.shelf_manifest_scan import repository as _repository

_NAME = re.compile(r"^\s*([A-Za-z0-9][A-Za-z0-9._-]*)")
_WORKSPACE_KEYS = frozenset({"workspace", "marker", "extra", "group"})
_WORKSPACE_MODIFIERS = frozenset({"editable", "package", "dev-dependency"})
_REMOVAL_DECISION = "/shelf-removal"
_WORKSPACE_DECISION = "/shelf-workspace-source"
_RERUN = "then rerun bare `blueprint`"


def _shelf_url(value: object) -> bool:
    return _repository(value) == _repository(shelf_sources.canonical_url())


@dataclass(frozen=True)
class _Reference:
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
class _Manifest:
    project: str
    owner: str
    references: tuple[_Reference, ...]
    entries: tuple[Entry, ...]
    names: frozenset[str]
    workspace_names: frozenset[str] = frozenset()
    workspace_root: bool = False
    snapshot: migration_snapshot.Snapshot | None = None
    members: frozenset[str] = frozenset()
    excluded: frozenset[str] = frozenset()
    raw_signal: bool = field(default=False, kw_only=True)


def _manifest_paths(repo: Path) -> tuple[list[Path], list[Entry]]:
    paths, problems = shelf_manifest_scan.manifest_paths(repo)
    errors: list[Entry] = []
    for path, reason in problems:
        file = path.relative_to(repo).as_posix()
        ref = _Reference(file, file, "manifests", "", None)
        errors.append(ref.entry(None, reason, blocked=True, decision=True))
    return paths, errors


def _unusable_manifest(repo: Path, path: Path, ref: _Reference, owner: str, known_names: set[str], *, reason: str) -> _Manifest:
    raw = b""
    try:
        resolved = path.resolve()
        if not resolved.is_relative_to(repo.resolve()):
            entry = ref.entry(None, f"{reason}; points outside the repo; shelf use cannot be ruled out", blocked=True, decision=True)
            return _Manifest(ref.project, owner, (), (entry,), frozenset())
        if resolved.is_file():
            with resolved.open("rb") as stream:
                raw = stream.read(shelf_manifest_scan.MAX_MANIFEST_BYTES + 1)
            if len(raw) > shelf_manifest_scan.MAX_MANIFEST_BYTES:
                reason = f"{reason}; {ref.file} too large: cannot rule out shelf use (limit {shelf_manifest_scan.MAX_MANIFEST_BYTES} bytes)"
                entry = ref.entry(None, reason, blocked=True, decision=True)
                return _Manifest(ref.project, owner, (), (entry,), frozenset())
        # A dangling symlink has no bytes and therefore no shelf signal to block on.
    except (OSError, RuntimeError) as exc:
        reason = f"{reason}; cannot inspect raw manifest bytes: {exc}"
        entry = ref.entry(None, f"{reason}; shelf use cannot be ruled out", blocked=True, decision=True)
        return _Manifest(ref.project, owner, (), (entry,), frozenset())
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
    return _Manifest(ref.project, owner, (), entries, frozenset())


def _discovery_snapshot(repo: Path, path: Path) -> migration_snapshot.Snapshot:
    if path.is_symlink():
        message = "symlinked manifest"
        raise migration_snapshot.PrepareError(message)
    return migration_snapshot.read_snapshot(repo, path.relative_to(repo).as_posix())


def _workspace_manifest_members(repo: Path, path: Path, data: dict[str, object], ref: _Reference, entries: list[Entry]) -> frozenset[str]:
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


def _read_manifest(repo: Path, path: Path, known_names: set[str]) -> _Manifest:
    project = path.parent.relative_to(repo).as_posix()
    file = path.relative_to(repo).as_posix()
    ref = _Reference(project, file, "", "", None)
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
) -> _Manifest:
    project = path.parent.relative_to(repo).as_posix()
    ref = _Reference(project, path.relative_to(repo).as_posix(), "", "", None)
    owner = shelf_manifest_scan.lock_owner(repo, path.parent)
    references: list[_Reference] = []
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
        match = _NAME.match(requirement)
        if match:
            name = canonical_name(match.group(1))
            references.append(replace(ref, selector=selector, name=name, before=requirement))
    members = _workspace_manifest_members(repo, path, data, ref, entries)
    workspace = toml_table(data, "tool", "uv", "workspace")
    exclusion_data: dict[str, object] = {"tool": {"uv": {"workspace": {"members": workspace.get("exclude", [])}}}}
    excluded = _workspace_manifest_members(repo, path, exclusion_data, ref, entries)
    return _Manifest(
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


def _has_shelf_use(manifest: _Manifest, known_names: set[str]) -> bool:
    return (
        bool(manifest.entries)
        or any(
            ref.name in known_names
            or ref.name.startswith("any-")
            or shelf_manifest_scan.source_signal(ref.source)
            or (ref.before is not None and _direct_shelf_requirement(ref.before, known_names))
            for ref in manifest.references
        )
        or manifest.raw_signal
    )


def _nonmember(manifest: _Manifest, root: _Manifest, known_names: set[str]) -> _Manifest:
    excluded = any(Path(manifest.project).is_relative_to(folder) for folder in root.excluded)
    if excluded or not _has_shelf_use(manifest, known_names):
        return manifest
    ref = _Reference(manifest.project, f"{manifest.project}/pyproject.toml", "workspace", "", None)
    reason = f"nearest enclosing workspace {root.project} does not list {manifest.project}; ambiguous membership"
    return replace(manifest, entries=(*manifest.entries, ref.entry(None, reason, blocked=True, decision=True)))


def _scope_manifests(manifests: list[_Manifest], boundaries: set[str], known_names: set[str]) -> list[_Manifest]:
    roots = {manifest.project: manifest for manifest in manifests if manifest.workspace_root}
    result: list[_Manifest] = []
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
            or (ref.before is not None and _direct_shelf_requirement(ref.before, workspace))
        )
        result.append(replace(manifest, owner=owner, references=references, names=manifest.names | local))
    return result


def _source_entries(ref: _Reference, target_tag: str, *, mixed: bool, known_names: set[str]) -> list[Entry]:
    source = ref.source
    if ref.name not in known_names and not ref.name.startswith("any-") and not shelf_manifest_scan.source_signal(source):
        return []
    if not isinstance(source, dict):
        reason = "ambiguous or conditional source list" if isinstance(source, list) else "ambiguous source: expected a source table"
        return [ref.entry(None, reason, blocked=True, decision=True)]
    if not _shelf_url(source.get("git")):
        reason = (
            "fork shelf source needs a separately reviewed migration"
            if _repository(source.get("git")).endswith("/shelf")
            else "unclassifiable shelf source: path/url or unsupported source shape"
        )
        return [ref.entry(None, reason, blocked=True, decision=True)]
    url = str(source["git"])
    if url != shelf_sources.canonical_url():
        spelling = replace(ref, selector=f"tool.uv.sources.{ref.source_key}.git", before=url)
        reason = "spelling differs from the one policy spelling, uv lock will fail on conflicting sources"
        return [spelling.entry(shelf_sources.canonical_url(), reason, blocked=True, decision=True)]
    issues = []
    if mixed and ref.before != target_tag:
        issues.append("mixed tags among shelf sources in this lock owner")
    if any(key in source for key in ("marker", "extra", "group")):
        issues.append("ambiguous or conditional shelf source")
    if "rev" in source or "branch" in source:
        issues.append("shelf source uses rev/branch instead of an unambiguous tag")
    if not isinstance(source.get("tag"), str):
        issues.append("shelf source has no string tag")
    elif ref.before is not None and re.match(r".+-v\d", ref.before) and not ref.before.startswith("blueprint-v"):
        issues.append("package-specific tag cannot define a shared shelf snapshot")
    if source.get("subdirectory") != f"packages/{ref.name}":
        issues.append(f"subdirectory must be packages/{ref.name}")
    if issues:
        return [ref.entry(target_tag, "; ".join(issues), blocked=True, decision=False)]
    return [] if ref.before == target_tag else [ref.entry(target_tag, "shared shelf snapshot", blocked=False, decision=False)]


def _rename_entry(ref: _Reference, new: str, names: frozenset[str]) -> Entry:
    if ref.selector.startswith("tool.uv.sources."):
        renamed = replace(ref, selector=f"tool.uv.sources.{ref.source_key}", before=ref.source_key)
        after = new
        subject = "source key"
    else:
        renamed = ref
        match = _NAME.match(ref.before or "")
        if match is None:
            message = f"requirement name was not parsed: {ref.before}"
            raise ValueError(message)
        after = (ref.before or "")[: match.start(1)] + new + (ref.before or "")[match.end(1) :]
        subject = "dependency name"
    collision = canonical_name(new) in names
    reason = f"{ref.name} was renamed {new}: " + (
        f"collision with existing new name; step: delete {ref.name} (its source and its dependency) and keep {new}, {_RERUN}"
        if collision
        else f"proposal to rename {subject}"
    )
    reason += shelf_sources.import_edit(ref.name)
    return renamed.entry(after, reason, blocked=collision, decision=False)


def _direct_shelf_requirement(requirement: str, known_names: set[str]) -> bool:
    match = _NAME.match(requirement)
    if match is None:
        return False
    suffix = requirement[match.end() :].lstrip()
    if suffix.startswith("["):
        suffix = suffix.partition("]")[2].lstrip()
    if not suffix.startswith("@"):
        return False
    url = suffix[1:].strip().split(";", 1)[0].strip().split("#", 1)[0]
    name = canonical_name(match.group(1))
    return name in known_names or name.startswith("any-") or shelf_manifest_scan.direct_signal(url)


def _requirement_entries(ref: _Reference, requirement: str, target_tag: str) -> list[Entry]:
    move = shelf_requirement.retag(requirement, target_tag)
    if move.problem is not None:
        return [ref.entry(None, move.problem, blocked=True, decision=True)]
    return [ref.entry(move.after, "shared shelf snapshot", blocked=False, decision=False)] if move.after is not None else []


def _rename_proposals(manifest: _Manifest, old: str, new: str, target_tag: str, *, mixed: bool, known_names: set[str]) -> list[Entry]:
    entries: list[Entry] = []
    for ref in manifest.references:
        if ref.name != old:
            continue
        if ref.selector.startswith("tool.uv.sources."):
            if ref.before == target_tag and _shelf_url(toml_table(ref.source).get("git")):
                reason = (
                    "incomplete snapshot: renamed package still uses its old name at the target tag; review the complete rename; "
                    f"step: write the source for the new name at the target tag by hand, delete the old one, {_RERUN}"
                )
                entries.append(ref.entry(None, reason, blocked=True, decision=True))
            source = toml_table(ref.source)
            held = source.get("subdirectory")
            checked = (
                replace(ref, source={**source, "subdirectory": f"packages/{old}"})
                if held in (f"packages/{ref.source_key}", f"packages/{new}")
                else ref
            )
            entries.extend(_source_entries(checked, target_tag, mixed=mixed, known_names=known_names))
            directory = replace(
                ref, selector=f"tool.uv.sources.{ref.source_key}.subdirectory", before=str(held) if held is not None else None
            )
            if held != f"packages/{new}":
                entries.append(directory.entry(f"packages/{new}", "renamed package subdirectory", blocked=False, decision=False))
        elif ref.before and _direct_shelf_requirement(ref.before, known_names):
            entries.append(
                ref.entry(
                    None,
                    "direct Git requirement needs a separately reviewed source proposal; "
                    f"step: require the new name and declare its source in [tool.uv.sources], {_RERUN}",
                    blocked=True,
                    decision=True,
                )
            )
        elif ref.selector.startswith("tool.uv.override-dependencies"):
            reason = f"override-dependencies re-pins a shelf package; step: delete the override, one snapshot tag needs none, {_RERUN}"
            entries.append(ref.entry(None, reason, blocked=True, decision=True))
        entries.append(_rename_entry(ref, new, manifest.names))
    return entries


def _proposals(manifest: _Manifest, target_tag: str, *, mixed: bool, known_names: set[str]) -> list[Entry]:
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
            entries.extend(_source_entries(ref, target_tag, mixed=mixed, known_names=known_names))
        elif ref.before and _direct_shelf_requirement(ref.before, known_names):
            entries.extend(_requirement_entries(ref, ref.before, target_tag))
        elif ref.name in known_names and ref.selector.startswith("tool.uv.override-dependencies"):
            entries.append(ref.entry(None, "override-dependencies re-pins a shelf package", blocked=True, decision=True))
    for old, new in sorted(renames.items()):
        entries.extend(_rename_proposals(manifest, old, new, target_tag, mixed=mixed, known_names=known_names))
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


def discover_snapshot(repo_root: Path, target_tag: str) -> Discovery:
    """Discover shelf edits and blockers without writes, processes or network access.

    Run this from the reviewed target engine: its bundled rename/removal maps are authoritative.
    `target_tag` labels the proposed snapshot; this function never fetches policy from another release.
    """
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
            if isinstance(ref.source, dict) and _shelf_url(ref.source.get("git")):
                source_names.setdefault(manifest.owner, set()).add(ref.name)
                if ref.name not in removed:
                    tags.setdefault(manifest.owner, set()).add(ref.before)
    for manifest in manifests:
        known = policy_names | source_names.get(manifest.owner, set())
        proposals = _proposals(manifest, target_tag, mixed=len(tags.get(manifest.owner, set())) > 1, known_names=known)
        entries.extend(
            entry
            if entry.decision_id.startswith((_REMOVAL_DECISION + "/", _WORKSPACE_DECISION + "/"))
            else replace(entry, decision_id=f"{manifest.owner}/shelf-snapshot")
            for entry in proposals
        )
    return Discovery(_block_decisions(entries), tuple(manifest.snapshot for manifest in manifests if manifest.snapshot is not None))


def discover(repo_root: Path, target_tag: str) -> tuple[Entry, ...]:
    """Discover proposals; callers needing approval identity use discover_snapshot."""
    return discover_snapshot(repo_root, target_tag).entries
