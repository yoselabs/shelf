from __future__ import annotations

from pathlib import PurePosixPath
from typing import TYPE_CHECKING

from blueprint.stacks.node.design_rules.node_sources import Sources, normalized, package, role

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence
    from pathlib import Path

    from blueprint.comment_ban import Hit
    from blueprint.escape_scan import Key
    from blueprint.stacks.node.design_rules.node_sources import SourceImport, WorkspacePart

RULES = ("node-part-contract", "node-contract-imports")
_MULTIPART = 2


def _destination(sources: Sources, imported: SourceImport) -> WorkspacePart | None:
    if imported.specifier.startswith("."):
        target = PurePosixPath(normalized(PurePosixPath(imported.path).parent / imported.specifier))
        return next((sources.parts[str(parent)] for parent in (target, *target.parents) if str(parent) in sources.parts), None)
    return next((part for part in sources.parts.values() if part.name and part.name == package(imported.specifier)), None)


def _contract_entries(sources: Sources) -> set[str]:
    return {
        target
        for part in sources.parts.values()
        for entry in part.contracts
        if (target := sources.resolve_path(PurePosixPath(part.root) / entry)) is not None
    }


def _contract_file(sources: Sources, entries: set[str], path: str) -> bool:
    if path in entries:
        return True
    part = sources.owners.get(path)
    return role(path) not in {"routes", "service", "repository"} and any(sources.owners.get(entry) == part for entry in entries)


def _part_import_findings(sources: Sources, selected: set[str]) -> dict[Key, tuple[str, ...]]:
    found: dict[Key, tuple[str, ...]] = {}
    for imported in sources.imports:
        owner = sources.owners.get(imported.path)
        other = _destination(sources, imported)
        if owner is None or other is None or owner == other or imported.path not in selected:
            continue
        if not (other.web or other.contracts):
            continue
        if imported.specifier == f"{other.name}/contract" and other.contracts and imported.type_only:
            continue
        key = RULES[0], imported.path
        message = "Export ./contract from the other part and use import type from its package/contract entry instead."
        found[key] = (*found.get(key, ()), f"{imported.path}:{imported.line}: {message}")
    return found


def _contract_import_findings(sources: Sources, selected: set[str]) -> dict[Key, tuple[str, ...]]:
    entries = _contract_entries(sources)
    found: dict[Key, tuple[str, ...]] = {}
    by_path: dict[str, list[SourceImport]] = {}
    for imported in sources.imports:
        by_path.setdefault(imported.path, []).append(imported)
    pending = sorted(entries)
    visited: set[str] = set()
    while pending:
        path = pending.pop()
        if path in visited:
            continue
        visited.add(path)
        for imported in by_path.get(path, ()):
            target = sources.resolve(path, imported.specifier)
            other = _destination(sources, imported)
            if package(imported.specifier) == "zod":
                continue
            if target is not None and _contract_file(sources, entries, target):
                pending.append(target)
                continue
            if other is not None and imported.specifier == f"{other.name}/contract" and imported.type_only and other.contracts:
                continue
            if path in selected:
                key = RULES[1], path
                message = (
                    "Keep contract files limited to Zod and other contract files; move implementation dependencies into a service instead."
                )
                found[key] = (*found.get(key, ()), f"{path}:{imported.line}: {message}")
    return found


def scan(repo: Path, files: Sequence[str], all_files: Sequence[str], hits: Sequence[Hit]) -> Mapping[Key, tuple[str, ...]]:
    sources = Sources(repo, all_files, hits)
    if len(sources.parts) < _MULTIPART:
        return {}
    selected = set(files)
    return _part_import_findings(sources, selected) | _contract_import_findings(sources, selected)
