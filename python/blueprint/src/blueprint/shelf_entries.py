from __future__ import annotations

import re
from dataclasses import replace
from typing import TYPE_CHECKING

from blueprint import shelf_manifest_scan, shelf_requirement, shelf_snapshot, shelf_sources
from blueprint.model import toml_table
from blueprint.names import canonical_name
from blueprint.shelf_manifest_scan import repository as _repository
from blueprint.shelf_refs import Manifest, Reference, shelf_url
from blueprint.tools import uv as uv_tool

if TYPE_CHECKING:
    from blueprint.migration import Entry

NAME = re.compile(r"^\s*([A-Za-z0-9][A-Za-z0-9._-]*)")
RERUN = "then rerun bare `blueprint`"


def source_entries(ref: Reference, target_tag: str, *, mixed: bool, known_names: set[str], versions: dict[str, str]) -> list[Entry]:
    source = ref.source
    if ref.name not in known_names and not ref.name.startswith("any-") and not shelf_manifest_scan.source_signal(source):
        return []
    if not isinstance(source, dict):
        reason = "ambiguous or conditional source list" if isinstance(source, list) else "ambiguous source: expected a source table"
        return [ref.entry(None, reason, blocked=True, decision=True)]
    if not shelf_url(source.get("git")):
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
    elif ref.before is not None and (carried := shelf_snapshot.problem(ref.name, ref.before, versions, target_tag)):
        issues.append(carried)
    directory = shelf_snapshot.subdirectory(ref.name) if ref.name in versions else None
    held_directory = source.get("subdirectory")
    if not shelf_snapshot.accepts_subdirectory(ref.name, held_directory):
        issues.append(f"subdirectory must be {directory or shelf_snapshot.legacy_subdirectory(ref.name)}")
    if issues:
        return [ref.entry(target_tag, "; ".join(issues), blocked=True, decision=False)]
    entries = [] if ref.before == target_tag else [ref.entry(target_tag, "shared shelf snapshot", blocked=False, decision=False)]
    if directory is not None and held_directory != directory:
        moved = replace(ref, selector=f"tool.uv.sources.{ref.source_key}.subdirectory", before=str(held_directory))
        entries.append(moved.entry(directory, "shelf package moved in the target inventory", blocked=False, decision=False))
    return entries


def rename_entry(ref: Reference, new: str, names: frozenset[str]) -> Entry:
    if ref.selector.startswith(uv_tool.SOURCE_PREFIX):
        renamed = replace(ref, selector=f"tool.uv.sources.{ref.source_key}", before=ref.source_key)
        after = new
        subject = "source key"
    else:
        renamed = ref
        match = NAME.match(ref.before or "")
        if match is None:
            message = f"requirement name was not parsed: {ref.before}"
            raise ValueError(message)
        after = (ref.before or "")[: match.start(1)] + new + (ref.before or "")[match.end(1) :]
        subject = "dependency name"
    collision = canonical_name(new) in names
    reason = f"{ref.name} was renamed {new}: " + (
        f"collision with existing new name; step: delete {ref.name} (its source and its dependency) and keep {new}, {RERUN}"
        if collision
        else f"proposal to rename {subject}"
    )
    reason += shelf_sources.import_edit(ref.name)
    return renamed.entry(after, reason, blocked=collision, decision=False)


def direct_shelf_requirement(requirement: str, known_names: set[str]) -> bool:
    match = NAME.match(requirement)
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


def requirement_entries(ref: Reference, requirement: str, target_tag: str, versions: dict[str, str]) -> list[Entry]:
    held = shelf_requirement.held_tag(requirement)
    if held is not None and (carried := shelf_snapshot.problem(ref.name, held, versions, target_tag)):
        return [ref.entry(None, f"direct Git requirement {ref.name}: {carried}", blocked=True, decision=False)]
    move = shelf_requirement.retag(requirement, target_tag)
    if move.problem is not None:
        return [ref.entry(None, move.problem, blocked=True, decision=True)]
    return [ref.entry(move.after, "shared shelf snapshot", blocked=False, decision=False)] if move.after is not None else []


def rename_proposals(
    manifest: Manifest, old: str, new: str, target_tag: str, *, mixed: bool, known_names: set[str], versions: dict[str, str]
) -> list[Entry]:
    entries: list[Entry] = []
    for ref in manifest.references:
        if ref.name != old:
            continue
        if ref.selector.startswith(uv_tool.SOURCE_PREFIX):
            if ref.before == target_tag and shelf_url(toml_table(ref.source).get("git")):
                reason = (
                    "incomplete snapshot: renamed package still uses its old name at the target tag; review the complete rename; "
                    f"step: write the source for the new name at the target tag by hand, delete the old one, {RERUN}"
                )
                entries.append(ref.entry(None, reason, blocked=True, decision=True))
            source = toml_table(ref.source)
            held = source.get("subdirectory")
            target_directory = shelf_snapshot.subdirectory(new)
            checked = (
                replace(ref, source={**source, "subdirectory": shelf_snapshot.legacy_subdirectory(old)})
                if held
                in {
                    f"{directory.rpartition('/')[0]}/{ref.source_key}"
                    for directory in (shelf_snapshot.legacy_subdirectory(old), target_directory)
                }
                or shelf_snapshot.accepts_subdirectory(new, held)
                else ref
            )
            entries.extend(source_entries(checked, target_tag, mixed=mixed, known_names=known_names, versions=versions))
            directory = replace(
                ref, selector=f"tool.uv.sources.{ref.source_key}.subdirectory", before=str(held) if held is not None else None
            )
            if held != target_directory:
                entries.append(directory.entry(target_directory, "renamed package subdirectory", blocked=False, decision=False))
        elif ref.before and direct_shelf_requirement(ref.before, known_names):
            entries.append(
                ref.entry(
                    None,
                    "direct Git requirement needs a separately reviewed source proposal; "
                    f"step: require the new name and declare its source in [tool.uv.sources], {RERUN}",
                    blocked=True,
                    decision=True,
                )
            )
        elif ref.selector.startswith("tool.uv.override-dependencies"):
            reason = f"override-dependencies re-pins a shelf package; step: delete the override, one snapshot tag needs none, {RERUN}"
            entries.append(ref.entry(None, reason, blocked=True, decision=True))
        entries.append(rename_entry(ref, new, manifest.names))
    return entries
