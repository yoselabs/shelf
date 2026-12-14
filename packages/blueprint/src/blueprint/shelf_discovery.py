"""Read-only shelf migration preflight using the running target release's policy maps."""

from __future__ import annotations

import re
import tomllib
from dataclasses import dataclass, replace
from pathlib import Path

from blueprint import migration_snapshot, shelf_sources
from blueprint.migration import Entry
from blueprint.model import SKIP_DIRS, as_list, toml_table
from blueprint.names import canonical_name

_NAME = re.compile(r"^\s*([A-Za-z0-9][A-Za-z0-9._-]*)")
_WORKSPACE_KEYS = frozenset({"workspace", "marker", "extra", "group"})
_WORKSPACE_MODIFIERS = frozenset({"editable", "package", "dev-dependency"})
_REMOVAL_DECISION = "shelf-removal"
_WORKSPACE_DECISION = "shelf-workspace-source"
_TOML_TOKEN = re.compile(
    r'"""(?:\\.|(?!""").)*"""'
    r"|'''(?:(?!''').)*'''"
    r'|"(?:\\.|[^"\\])*"'
    r"|'[^']*'"
    r"|#[^\r\n]*|[{}]",
    re.DOTALL,
)


def _repository(value: object) -> str:
    if not isinstance(value, str):
        return ""
    url = value.strip().lower().removeprefix("git+").split("#", 1)[0].split("?", 1)[0]
    if url.startswith("github:"):
        host, path = "github.com", url.removeprefix("github:")
    elif "://" in url:
        host, _, path = url.split("://", 1)[1].partition("/")
        host = host.rsplit("@", 1)[-1].split(":", 1)[0]
    else:
        host, _, path = url.partition(":")
        host = host.rsplit("@", 1)[-1]
    path = path.lstrip("/").split("@", 1)[0]
    path = re.split(r"/(?:tree|archive|blob)/", path, maxsplit=1)[0].rstrip("/").removesuffix(".git")
    return f"{host.removeprefix('www.')}/{path}"


def _shelf_url(value: object) -> bool:
    return _repository(value) == _repository(shelf_sources.canonical_url())


def _source_signal(value: object) -> bool:
    if isinstance(value, dict):
        return any(_source_signal(item) for item in value.values())
    if isinstance(value, list):
        return any(_source_signal(item) for item in value)
    return isinstance(value, str) and (_repository(value).endswith("/shelf") or "shelf" in value.lower().split("/"))


def _source_value(text: str, value: dict[str, object]) -> str:
    starts: list[int] = []
    for token in _TOML_TOKEN.finditer(text):
        if token.group() == "{":
            starts.append(token.start())
        elif token.group() == "}":
            literal = text[starts.pop() : token.end()]
            if tomllib.loads(f"source = {literal}")["source"] == value:
                return literal
    return str(value)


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


def _manifest_paths(repo: Path) -> tuple[list[Path], list[Entry]]:
    paths: list[Path] = []
    errors: list[Entry] = []

    def unavailable(exc: OSError) -> None:
        path = Path(exc.filename) if exc.filename else repo
        file = path.relative_to(repo).as_posix()
        ref = _Reference(file, file, "manifests", "", None)
        errors.append(ref.entry(None, f"cannot enumerate manifests: {exc}", blocked=True, decision=True))

    pending = [repo]
    while pending:
        here = pending.pop()
        try:
            children = sorted(here.iterdir())
        except OSError as exc:
            unavailable(exc)
            continue
        for path in children:
            if path.name == "pyproject.toml":
                paths.append(path)
            elif path.name not in SKIP_DIRS and not path.name.startswith(".") and not path.is_symlink() and path.is_dir():
                pending.append(path)
    return sorted(paths), errors


def _lock_owner(repo: Path, folder: Path) -> str:
    for parent in (folder, *folder.parents):
        if (parent / "uv.lock").is_file() or parent == repo:
            return parent.relative_to(repo).as_posix()
    message = f"manifest is outside repository: {folder}"
    raise ValueError(message)


def _requirements(data: dict[str, object]) -> list[tuple[str, str]]:
    project = toml_table(data, "project")
    uv = toml_table(data, "tool", "uv")
    arrays = [
        ("project.dependencies", project.get("dependencies")),
        ("build-system.requires", toml_table(data, "build-system").get("requires")),
    ]
    arrays.extend(
        (f"tool.uv.{key}", uv.get(key))
        for key in ("override-dependencies", "dev-dependencies", "constraint-dependencies", "build-constraint-dependencies")
    )
    for table, groups in (
        ("project.optional-dependencies", toml_table(project, "optional-dependencies")),
        ("dependency-groups", toml_table(data, "dependency-groups")),
        ("tool.uv.extra-build-dependencies", toml_table(uv, "extra-build-dependencies")),
    ):
        arrays.extend((f"{table}.{name}", value) for name, value in sorted(groups.items()))
    requirements: list[tuple[str, str]] = []
    for selector, items in arrays:
        for index, value in enumerate(as_list(items)):
            field = f"{selector}[{index}]"
            requirement = value.get("requirement") if isinstance(value, dict) else value
            if isinstance(value, dict):
                field += ".requirement"
            if isinstance(requirement, str):
                requirements.append((field, requirement))
    return requirements


def _read_manifest(repo: Path, path: Path, known_names: set[str]) -> _Manifest:
    project = path.parent.relative_to(repo).as_posix()
    file = path.relative_to(repo).as_posix()
    ref = _Reference(project, file, "", "", None)
    owner = _lock_owner(repo, path.parent)
    if path.is_symlink():
        entry = ref.entry(None, "symlinked manifest: target was not read", blocked=True, decision=True)
        return _Manifest(project, owner, (), (entry,), frozenset())
    try:
        snapshot = migration_snapshot.read_snapshot(repo, file)
        text = snapshot.data.decode("utf-8")
        data = tomllib.loads(text)
    except (OSError, UnicodeError, tomllib.TOMLDecodeError, migration_snapshot.PrepareError) as exc:
        entry = ref.entry(None, f"cannot parse TOML manifest: {exc}", blocked=True, decision=True)
        return _Manifest(project, owner, (), (entry,), frozenset())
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
                    ambiguous = replace(ref, selector=f"tool.uv.sources.{name}", before=_source_value(text, value))
                    reason = "ambiguous source: workspace=true is combined with another source selector"
                    entry = ambiguous.entry(None, reason, blocked=True, decision=True)
                    entries.append(replace(entry, decision_id=f"{project}/{_WORKSPACE_DECISION}/{canonical_name(name)}"))
                continue
            selector = f"tool.uv.sources.{name}"
            tag = value.get("tag") if isinstance(value, dict) else None
            references.append(
                replace(
                    ref, selector=f"{selector}.tag", name=canonical_name(name), before=tag if isinstance(tag, str) else None, source=value
                )
            )
    for selector, requirement in _requirements(data):
        match = _NAME.match(requirement)
        if match:
            name = canonical_name(match.group(1))
            references.append(replace(ref, selector=selector, name=name, before=requirement))
    return _Manifest(
        project,
        owner,
        tuple(references),
        tuple(entries),
        frozenset(r.name for r in references) | workspace_names,
        frozenset(workspace_names),
        isinstance(toml_table(data, "tool", "uv").get("workspace"), dict),
        snapshot,
    )


def _owner(project: str, boundaries: set[str]) -> str:
    folder = Path(project)
    return next(parent.as_posix() for parent in (folder, *folder.parents) if parent.as_posix() in boundaries)


def _scope_manifests(manifests: list[_Manifest], boundaries: set[str]) -> list[_Manifest]:
    scoped = [replace(manifest, owner=_owner(manifest.project, boundaries)) for manifest in manifests]
    local: dict[str, set[str]] = {}
    for manifest in scoped:
        local.setdefault(manifest.owner, set()).update(manifest.workspace_names)
    result: list[_Manifest] = []
    for manifest in scoped:
        overrides = {ref.name for ref in manifest.references if ref.selector.startswith("tool.uv.sources.")}
        workspace = local[manifest.owner] - overrides
        references = tuple(
            ref
            for ref in manifest.references
            if ref.source is not None
            or ref.name not in workspace
            or (ref.before is not None and _direct_shelf_requirement(ref.before, workspace))
        )
        result.append(replace(manifest, references=references, names=manifest.names | local[manifest.owner]))
    return result


def _source_entries(ref: _Reference, target_tag: str, *, mixed: bool, known_names: set[str]) -> list[Entry]:
    source = ref.source
    if ref.name not in known_names and not ref.name.startswith("any-") and not _source_signal(source):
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
    if ref.before is None:
        issues.append("shelf source has no string tag")
    elif re.match(r".+-v\d", ref.before) and not ref.before.startswith("blueprint-v"):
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
    reason = f"{ref.name} was renamed {new}: " + ("collision with existing new name" if collision else f"proposal to rename {subject}")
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
    return name in known_names or name.startswith("any-") or _source_signal(url) or "yoselabs" in url.lower()


def _rename_proposals(manifest: _Manifest, old: str, new: str, target_tag: str, *, mixed: bool, known_names: set[str]) -> list[Entry]:
    entries: list[Entry] = []
    for ref in manifest.references:
        if ref.name != old:
            continue
        if ref.selector.startswith("tool.uv.sources."):
            if ref.before == target_tag and _shelf_url(toml_table(ref.source).get("git")):
                reason = "incomplete snapshot: renamed package still uses its old name at the target tag; review the complete rename"
                entries.append(ref.entry(None, reason, blocked=True, decision=True))
            source = toml_table(ref.source)
            held = source.get("subdirectory")
            checked = replace(ref, source={**source, "subdirectory": f"packages/{old}"}) if held == f"packages/{ref.source_key}" else ref
            entries.extend(_source_entries(checked, target_tag, mixed=mixed, known_names=known_names))
            directory = replace(
                ref, selector=f"tool.uv.sources.{ref.source_key}.subdirectory", before=str(held) if held is not None else None
            )
            entries.append(directory.entry(f"packages/{new}", "renamed package subdirectory", blocked=False, decision=False))
        elif ref.before and _direct_shelf_requirement(ref.before, known_names):
            entries.append(
                ref.entry(None, "direct Git requirement needs a separately reviewed source proposal", blocked=True, decision=True)
            )
        elif ref.selector.startswith("tool.uv.override-dependencies"):
            entries.append(ref.entry(None, "override-dependencies re-pins a shelf package", blocked=True, decision=True))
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
            entries.append(replace(entry, decision_id=f"{manifest.project}/{_REMOVAL_DECISION}/{ref.name}"))
            continue
        if ref.name in renames:
            continue
        if ref.selector.startswith("tool.uv.sources."):
            entries.extend(_source_entries(ref, target_tag, mixed=mixed, known_names=known_names))
        elif ref.before and _direct_shelf_requirement(ref.before, known_names):
            entries.append(
                ref.entry(None, "direct Git requirement needs a separately reviewed source proposal", blocked=True, decision=True)
            )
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
    manifests = _scope_manifests(manifests, boundaries)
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
            if entry.decision_id.startswith((f"{manifest.project}/{_REMOVAL_DECISION}/", f"{manifest.project}/{_WORKSPACE_DECISION}/"))
            else replace(entry, decision_id=f"{manifest.owner}/shelf-snapshot")
            for entry in proposals
        )
    return Discovery(_block_decisions(entries), tuple(manifest.snapshot for manifest in manifests if manifest.snapshot is not None))


def discover(repo_root: Path, target_tag: str) -> tuple[Entry, ...]:
    """Discover proposals; callers needing approval identity use discover_snapshot."""
    return discover_snapshot(repo_root, target_tag).entries
