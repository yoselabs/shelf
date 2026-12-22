"""The fixes of the banned-tool rows `tools.biome-only` and `tools.prek-only`: remove the foreign tool, install the one that replaces it."""

from __future__ import annotations

from pathlib import PurePosixPath
from typing import TYPE_CHECKING

from blueprint.concerns.git_hooks import gate_hooks
from blueprint.concerns.tools import banned
from blueprint.fix import Fix
from blueprint.tools import biome as biome_tool

if TYPE_CHECKING:
    from blueprint.model import Context

_BIOME_CONFIG = '{\n  "linter": { "enabled": true, "rules": { "recommended": true } },\n  "formatter": { "enabled": true }\n}\n'


def _pnpm_in(folder: str, *words: str) -> list[str]:
    return ["pnpm", *(["--dir", folder] if folder else []), *words]


def _manifest_folder(manifest: str) -> str:
    return str(PurePosixPath(manifest).parent).removeprefix(".")


def _node_removals(ctx: Context, family: banned.Family) -> tuple[dict[str, list[str]], list[str]]:
    """The node dependencies (manifest -> names) and the config files of the family's foreign tools."""
    removals: dict[str, list[str]] = {}
    files: list[str] = []
    for tool in family.tools:
        for manifest, name in banned.node_dep_hits(ctx, tool):
            removals.setdefault(manifest, []).append(name)
        files += banned.named_files(ctx, tool)
    return removals, files


def replace_with_biome(ctx: Context) -> Fix | None:
    """Remove eslint and prettier (dependencies, config files) and install Biome with a config where the first manifest is."""
    family = next(f for f in banned.families() if f.id == "biome-only")
    removals, files = _node_removals(ctx, family)
    if not removals and not files:
        return None
    folders = [_manifest_folder(m) for m in sorted(removals)] or [""]
    commands = [_pnpm_in(_manifest_folder(m), "remove", *sorted(names)) for m, names in sorted(removals.items())]
    commands.append(_pnpm_in(folders[0], *family.replace_with[1:]))
    config = str(PurePosixPath(folders[0]) / biome_tool.JSON).removeprefix("./")
    creates = {} if any((ctx.repo / c).is_file() for c in (config, config + "c")) else {config: _BIOME_CONFIG}
    return Fix(commands=commands, creates=creates, deletes=sorted(set(files)))


def _uv_removals(ctx: Context, family: banned.Family) -> list[list[str]]:
    """`uv remove` per python dependency of a foreign hook tool, at the place (group, extra) and in the folder that holds it."""
    hits = sorted({hit for tool in family.tools for hit in banned.python_dep_hits(ctx, tool)})
    return [
        ["uv", "remove", *(["--directory", folder] if folder else []), *flags, name]
        for manifest, flags, name in hits
        for folder in [_manifest_folder(manifest)]
    ]


def replace_with_prek(ctx: Context) -> Fix | None:
    """One git hook tool (owner decision 2026-12-18): remove the foreign tool (node dependencies, config files), write the hook config
    when the repo has none, install prek's hooks."""
    family = next(f for f in banned.families() if f.id == "prek-only")
    removals, files = _node_removals(ctx, family)
    commands = [_pnpm_in(_manifest_folder(m), "remove", *sorted(names)) for m, names in sorted(removals.items())]
    commands += _uv_removals(ctx, family)
    commands.append(gate_hooks.hooks_install_command(ctx))
    return Fix(commands=commands, creates=gate_hooks.hook_config_to_write(ctx), deletes=sorted(set(files)))
