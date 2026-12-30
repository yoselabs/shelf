from __future__ import annotations

from pathlib import PurePosixPath

from blueprint import sample_data, sample_imports
from blueprint.model import Context, Finding, check, failing, passing, walk
from blueprint.projects import fixture_roots


@check(
    "layout.sample-data",
    "project tests/fixtures and evals/**/fixtures are sample data: no inbound imports, package initializer or conftest",
    layer="stack",
)
def sample_data_row(ctx: Context) -> Finding:
    roots = (".", *fixture_roots(ctx.repo))
    listing = ctx.listing()
    visible = listing.visible if listing is not None else tuple(p.relative_to(ctx.repo).as_posix() for p in walk(ctx.repo, "*"))
    files = {rel for rel in visible if (ctx.repo / rel).is_file() and not (ctx.repo / rel).is_symlink()}
    samples = {rel for rel in files if sample_data.position(rel, roots) is not None}
    targets = samples | {p.as_posix() for rel in samples for p in PurePosixPath(rel).parents if sample_data.position(p.as_posix(), roots)}
    suffixes = sample_imports.module_suffixes(targets)
    problems = [
        f"{rel}: a fixtures folder cannot hold {PurePosixPath(rel).name}"
        for rel in sorted(samples)
        if PurePosixPath(rel).name in {"conftest.py", "__init__.py"}
        and PurePosixPath(rel).parent.as_posix() == sample_data.position(rel, roots)
    ]
    for rel in sorted(files - samples):
        if PurePosixPath(rel).suffix not in {
            ".py",
            ".pyi",
            ".js",
            ".jsx",
            ".ts",
            ".tsx",
            ".mjs",
            ".cjs",
            ".mts",
            ".cts",
            ".vue",
            ".svelte",
        }:
            continue
        for target, line in sample_imports.references(rel, ctx.read(rel) or "", roots, suffixes):
            if target in targets:
                problems.append(f"{rel}:{line}: imports sample data {target}")
    if problems:
        return failing(
            "; ".join(dict.fromkeys(problems)),
            "move imported helpers into ordinary code; keep data in project tests/fixtures or evals/**/fixtures; "
            "remove the collection hook and package initializer from the fixtures folder itself",
        )
    return passing("sample data is not imported and fixtures folders are neither packages nor collection scopes; evals is optional")
