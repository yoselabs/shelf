from __future__ import annotations

from typing import TYPE_CHECKING

from blueprint.stacks.node.design_rules.node_sources import FRAMEWORKS, Sources, is_test, package, role

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence
    from pathlib import Path

    from blueprint.comment_ban import Hit
    from blueprint.escape_scan import Key

RULES = ("node-service-framework", "node-feature-layers", "node-feature-cycle")


def _reaches(graph: dict[str, set[str]], start: str, end: str) -> bool:
    pending = [start]
    visited: set[str] = set()
    while pending:
        node = pending.pop()
        if node == end:
            return True
        if node not in visited:
            visited.add(node)
            pending.extend(graph.get(node, ()))
    return False


def scan(repo: Path, files: Sequence[str], all_files: Sequence[str], hits: Sequence[Hit]) -> Mapping[Key, tuple[str, ...]]:
    sources = Sources(repo, all_files, hits)
    selected = set(files)
    found: dict[Key, tuple[str, ...]] = {}
    graphs: dict[str, dict[str, set[str]]] = {}
    edges: list[tuple[str, int, str, str, str]] = []
    for imported in sources.imports:
        path = imported.path
        part = sources.owners.get(path)
        if part is None or not part.web or is_test(path):
            continue
        feature = part.feature(path)
        rule, message = "", ""
        if feature is not None and role(path) == "service" and package(imported.specifier) in FRAMEWORKS:
            rule = RULES[0]
            message = "Keep web framework imports in routes; pass plain values to the service instead."
        target = sources.resolve(path, imported.specifier)
        if target is not None and sources.owners.get(target) == part and feature is not None:
            other = part.feature(target)
            forbidden = (
                part.composition(target)
                or (role(path) == "routes" and role(target) == "repository")
                or (role(path) == "repository" and role(target) in {"routes", "service"})
                or (other is not None and other != feature and role(target) in {"routes", "repository"})
            )
            if forbidden:
                rule = RULES[1]
                message = (
                    "Call the feature's service instead; inject composition-root dependencies and keep routes and repositories private."
                )
            if other is not None and other != feature and not imported.type_only:
                graphs.setdefault(part.root, {}).setdefault(feature, set()).add(other)
                edges.append((path, imported.line, part.root, feature, other))
        if rule and path in selected:
            key = rule, path
            found[key] = (*found.get(key, ()), f"{path}:{imported.line}: {message}")
    for path, line, root, feature, other in edges:
        if path in selected and _reaches(graphs[root], other, feature):
            key = RULES[2], path
            message = f"Break the feature cycle {feature} -> {other}; inject a collaborator or import a shared type instead."
            found[key] = (*found.get(key, ()), f"{path}:{line}: {message}")
    return found
