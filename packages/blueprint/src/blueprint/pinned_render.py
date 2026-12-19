"""Render with the blueprint the repo pins, not the one that runs `apply` (shelf-nbmm.162).

The gate's `repo:blueprint` step runs the repo's pinned `blueprint gate render --check`. `apply` renders with the engine in its own
process, which may be another build than the pin (a checkout ahead of the tag it names), so the two renders differ and the gate is red
the moment apply ends. A consumer must be reproducible from its pin: the last write of an apply is the pinned engine's own render.
"""

from __future__ import annotations

import tomllib
from typing import TYPE_CHECKING

from blueprint import shelf_sources, upgrade_steps
from blueprint.names import canonical_name
from blueprint.stack_manifests import python_stack_folder

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path

_PACKAGE = "blueprint"


def command(repo: Path) -> tuple[str, ...] | None:
    """The command that runs the pinned blueprint's render, in the folder the gate runs it from; None when the repo pins none."""
    folder = python_stack_folder(repo)
    manifest = repo / folder / "pyproject.toml"
    if not manifest.is_file():
        return None
    try:
        data = tomllib.loads(manifest.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError):
        return None
    if not any(canonical_name(name) == _PACKAGE for name in shelf_sources.sources(data)):
        return None
    project = () if folder == "." else ("--project", folder)
    return ("uv", "run", *project, "--frozen", "blueprint", "gate", "render")


def run(repo: Path, env: Mapping[str, str]) -> tuple[str, ...] | None:
    """Render with the pinned engine; the command it ran, or None when the repo pins none. A failure raises (BlueprintError)."""
    argv = command(repo)
    if argv is not None:
        upgrade_steps.run_process(argv, cwd=repo, env=env)
    return argv
