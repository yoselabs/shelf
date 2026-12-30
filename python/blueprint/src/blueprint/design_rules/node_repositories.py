from __future__ import annotations

from pathlib import PurePosixPath
from typing import TYPE_CHECKING

from blueprint.design_rules.node_sources import Sources, is_test, package, role

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence
    from pathlib import Path

    from blueprint.comment_ban import Hit
    from blueprint.escape_scan import Key

RULES = ("node-repository-import", "node-repository-query")
_DATABASES = frozenset({"pg", "kysely", "postgres", "drizzle-orm", "@prisma/client", "mysql2", "better-sqlite3", "node:sqlite", "mongodb"})


def _plumbing(path: str, root: str) -> bool:
    local = PurePosixPath(path).relative_to(root)
    return (
        role(path) == "repository"
        or local.stem in {"db", "database", "schema"}
        or bool({"db", "database", "migrations", "platform"}.intersection(local.parts[:-1]))
    )


def scan(repo: Path, files: Sequence[str], all_files: Sequence[str], hits: Sequence[Hit]) -> Mapping[Key, tuple[str, ...]]:
    sources = Sources(repo, all_files, hits)
    selected = {
        path
        for path in files
        if (part := sources.owners.get(path)) is not None and part.web and not is_test(path) and not _plumbing(path, part.root)
    }
    found: dict[Key, tuple[str, ...]] = {}
    for imported in sources.imports:
        if imported.path in selected and not imported.type_only and package(imported.specifier) in _DATABASES:
            key = RULES[0], imported.path
            message = "Import database values in a repository or database plumbing; pass a repository into the service instead."
            found[key] = (*found.get(key, ()), f"{imported.path}:{imported.line}: {message}")
    for hit in sources.queries:
        if hit.path in selected:
            key = RULES[1], hit.path
            message = "Move this query into a repository or database plumbing; call the repository from the service instead."
            found[key] = (*found.get(key, ()), f"{hit.path}:{hit.line}: {message}")
    return found
