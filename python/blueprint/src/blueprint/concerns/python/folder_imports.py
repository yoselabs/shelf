from __future__ import annotations

import ast
from pathlib import PurePosixPath
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Iterator

    from blueprint.model import Context

_ENTRY = frozenset({"__init__", "__main__"})


def _package(ctx: Context, folder: str) -> list[str]:
    parts = list(PurePosixPath(folder).parts)
    if "src" in parts:
        return parts[len(parts) - parts[::-1].index("src") :]
    first = len(parts)
    while first and (ctx.repo.joinpath(*parts[:first]) / "__init__.py").is_file():
        first -= 1
    return parts[first:]


def _targets(tree: ast.Module, package: list[str]) -> Iterator[list[str]]:
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            yield from (alias.name.split(".") for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            base = package[: len(package) - node.level + 1] if node.level else []
            base = [*base, *(node.module.split(".") if node.module else [])]
            yield from ([*base, alias.name] for alias in node.names)


def folder_imports(ctx: Context, folder: str, files: tuple[str, ...]) -> dict[str, list[str]]:
    sources = {PurePosixPath(f).stem: f for f in files if f.endswith(".py") and PurePosixPath(f).stem not in _ENTRY}
    package = _package(ctx, folder)
    found: dict[str, list[str]] = {}
    for name, rel in sorted(sources.items()):
        try:
            tree = ast.parse(ctx.read(rel) or "")
        except (SyntaxError, ValueError) as error:
            ctx.notices.append(f"cannot parse {rel} for import grouping advice; omitting its imports: {error}")
            found[name] = []
            continue
        siblings = {t[len(package)] for t in _targets(tree, package) if t[: len(package)] == package and len(t) > len(package)}
        found[name] = sorted((siblings & sources.keys()) - {name})
    return found
