"""Where a repo's hook config is: `.config/pre-commit-config.yaml` first, `.pre-commit-config.yaml` at the root second (ADR 0035).

prek 0.6.0 (probed 2026-12-05) finds no config in `.config/` by itself: the hooks must be installed with
`prek install -c .config/pre-commit-config.yaml`, which bakes `--config=` into every shim.
The root file is read only while repos on older pins move, so a repo that has not moved yet is judged as before.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pathlib import Path

    from blueprint.model import Context

ROOT = ".pre-commit-config.yaml"
MOVED = ".config/pre-commit-config.yaml"
MOVED_INSTALL = f"prek install -c {MOVED}"


def locate(repo: Path) -> str:
    """The repo-relative path of the hook config: the one in `.config/`, else the root one; `.config/`'s name when there is none."""
    if (repo / MOVED).is_file() or not (repo / ROOT).is_file():
        return MOVED
    return ROOT


def install_command(repo: Path) -> str:
    """The command that installs this repo's hooks: it names the config when the config is not at the root."""
    return "prek install" if locate(repo) == ROOT else MOVED_INSTALL


def read(ctx: Context) -> str | None:
    """The text of the hook config, or None when the repo has none."""
    return ctx.read(locate(ctx.repo))
