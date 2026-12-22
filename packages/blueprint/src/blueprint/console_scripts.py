"""The console scripts a repo declares: read by the cli-help row and by fact detection (the kernel never imports a row)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from blueprint.model_walk import toml_table

if TYPE_CHECKING:
    from blueprint.model import Context


def console_scripts(ctx: Context) -> dict[str, str]:
    """`[project.scripts]` of the root and each uv workspace member: each console script and the module it runs."""
    root = ctx.toml(ctx.py("pyproject.toml"))
    members = toml_table(root, "tool", "uv", "workspace").get("members", [])
    dirs = [
        d.relative_to(ctx.repo).as_posix() for m in (members if isinstance(members, list) else []) for d in sorted(ctx.repo.glob(str(m)))
    ]
    manifests = [root, *(ctx.toml(f"{d}/pyproject.toml") for d in dirs)]
    return {name: str(target).split(":", 1)[0] for data in manifests for name, target in toml_table(data, "project", "scripts").items()}
