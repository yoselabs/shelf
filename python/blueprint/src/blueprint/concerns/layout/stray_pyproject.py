from __future__ import annotations

from pathlib import Path

from blueprint import sample_data
from blueprint.model import SKIP_DIRS, Context, Finding, FixedBy, check, failing, not_applicable, passing, walk
from blueprint.projects import fixture_roots
from blueprint.tools import pin_project
from blueprint.tools import uv as uv_tool

_ID = "layout.no-stray-pyproject"
_STATEMENT = "a pyproject.toml has Python code under it or pins Blueprint in the checks tooling project (ADR 0042)"
_DEPTH = 4
_NOT_OURS = frozenset({"examples", "testdata", "vendor", "third_party", "site-packages"})


def _has_python(folder: Path) -> bool:
    for entry in sorted(folder.iterdir()):
        if entry.is_file() and entry.suffix == ".py":
            return True
        if entry.is_dir() and entry.name not in SKIP_DIRS and _has_python(entry):
            return True
    return False


def judge(ctx: Context) -> Finding:
    roots = fixture_roots(ctx.repo)
    manifests = [
        path.relative_to(ctx.repo).as_posix()
        for path in walk(ctx.repo, "pyproject.toml", _DEPTH)
        if not _NOT_OURS & set(path.relative_to(ctx.repo).parts)
        and sample_data.position(path.relative_to(ctx.repo).as_posix(), roots) is None
    ]
    if not manifests:
        return not_applicable("no pyproject.toml")
    stray = [rel for rel in manifests if not pin_project.owns(ctx.repo, str(Path(rel).parent)) and not _has_python((ctx.repo / rel).parent)]
    if not stray:
        return passing("every pyproject.toml has Python code under it or pins Blueprint tooling")
    removals = " ".join(
        stray
        + [
            f"{Path(rel).parent.as_posix()}/uv.lock".removeprefix("./")
            for rel in stray
            if (ctx.repo / Path(rel).parent / uv_tool.LOCK).is_file()
        ]
    )
    return failing(
        ", ".join(f"{rel}: no Python code under {Path(rel).parent.as_posix()}/" for rel in stray),
        f"`git rm {removals}` (and any `[tool.*]` config that only served it); a repo with no Python code carries no Python toolchain",
        FixedBy.OWNER,
    )


check(_ID, _STATEMENT, layer="stack")(judge)
