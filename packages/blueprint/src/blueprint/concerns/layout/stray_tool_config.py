"""`layout.no-stray-tool-config`: a tool's config for a stack the repo does not have is deprecated (ADR 0042).

A `biome.json` in a repo with no Node code, a `ruff.toml` in a repo with no Python: a leftover that makes a reader think the tool runs.
Only a repo-wide absence is judged: while the stack exists anywhere, its configs are where its folder put them.
"""

from __future__ import annotations

from pathlib import Path

from blueprint.model import Context, Finding, FixedBy, check, failing, passing, walk
from blueprint.tools import biome as biome_tool
from blueprint.tools import importlinter as importlinter_tool
from blueprint.tools import knip as knip_tool
from blueprint.tools.pyrefly import FILE as PYREFLY_FILE
from blueprint.tools.ruff import CONFIG_FILES as RUFF_CONFIG_FILES

_ID = "layout.no-stray-tool-config"
_STATEMENT = "a tool config for a stack the repo does not have is deprecated and removed (ADR 0042)"
_DEPTH = 4
# Folders whose files are inputs the repo judges or teaches with, never its own.
_NOT_OURS = frozenset({"fixtures", "examples", "testdata", "vendor", "third_party", "site-packages"})
# (the stacks that own these configs, the config file names): short on purpose, a file two stacks share is not here.
_OWNED: tuple[tuple[frozenset[str], tuple[str, ...]], ...] = (
    (
        frozenset({"node", "node-tooling"}),
        (
            biome_tool.JSON,
            biome_tool.JSONC,
            knip_tool.JSON,
            knip_tool.JSONC,
            ".dependency-cruiser.cjs",
            ".dependency-cruiser.js",
            ".dependency-cruiser.mjs",
        ),
    ),
    (frozenset({"python", "python-uv"}), (*RUFF_CONFIG_FILES, PYREFLY_FILE, importlinter_tool.FILE)),
)


def _stray(ctx: Context, names: tuple[str, ...]) -> list[str]:
    """Repo-relative paths of `names` outside any fixtures-like folder, within `_DEPTH` folders."""
    found = (p.relative_to(ctx.repo) for name in names for p in walk(ctx.repo, name, _DEPTH, ctx.profile.ignore))
    return sorted(rel.as_posix() for rel in found if not _NOT_OURS & set(rel.parts))


def judge(ctx: Context) -> Finding:
    """Pass when every tool config belongs to a stack the repo has; else name each stray file and the `git rm`."""
    stray = [path for stacks, names in _OWNED if not stacks & set(ctx.profile.stacks) for path in _stray(ctx, names)]
    if not stray:
        return passing("every tool config belongs to a stack the repo has")
    return failing(
        ", ".join(f"{path}: no {Path(path).name.split('.')[0]} stack in this repo" for path in stray),
        f"`git rm {' '.join(stray)}`; a config for a tool that never runs only misleads (or declare the stack, if its code is coming)",
        FixedBy.OWNER,
    )


check(_ID, _STATEMENT, layer="stack")(judge)
