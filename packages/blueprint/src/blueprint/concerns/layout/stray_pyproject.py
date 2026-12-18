"""`layout.no-stray-pyproject`: a `pyproject.toml` with no Python code under it is deprecated (ADR 0042).

Every repo has one shape: its verticals hold code, and a manifest of a language nobody wrote in is a leftover that drags a Python
toolchain into the gate. A code base under any folder name is one vertical; only the manifest with no `.py` beneath it is judged.
"""

from __future__ import annotations

from pathlib import Path

from blueprint.model import SKIP_DIRS, Context, Finding, FixedBy, check, failing, not_applicable, passing, walk
from blueprint.tools import uv as uv_tool

_ID = "layout.no-stray-pyproject"
_STATEMENT = "a pyproject.toml has Python code under it; with none it is deprecated and removed (ADR 0042)"
_DEPTH = 4
# Folders whose manifests are inputs the repo judges or teaches with, never its own.
_NOT_OURS = frozenset({"fixtures", "examples", "testdata", "vendor", "third_party", "site-packages"})


def _has_python(folder: Path) -> bool:
    """Whether a `.py` file sits under `folder`, never looking into SKIP_DIRS."""
    for entry in sorted(folder.iterdir()):
        if entry.is_file() and entry.suffix == ".py":
            return True
        if entry.is_dir() and entry.name not in SKIP_DIRS and _has_python(entry):
            return True
    return False


def judge(ctx: Context) -> Finding:
    """Pass when every pyproject.toml has Python code under its folder; else name each one and the `git rm`."""
    manifests = [
        path.relative_to(ctx.repo).as_posix()
        for path in walk(ctx.repo, "pyproject.toml", _DEPTH)
        if not _NOT_OURS & set(path.relative_to(ctx.repo).parts)
    ]
    if not manifests:
        return not_applicable("no pyproject.toml")
    stray = [rel for rel in manifests if not _has_python((ctx.repo / rel).parent)]
    if not stray:
        return passing("every pyproject.toml has Python code under it")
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
