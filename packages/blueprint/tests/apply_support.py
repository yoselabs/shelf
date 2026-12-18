"""What the old `blueprint init` did, for a test that needs a repo set up: the plan the repo shows, written."""

from __future__ import annotations

from typing import TYPE_CHECKING

from blueprint import init
from blueprint.config import SettingsConfig

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path


def apply_plan(root: Path, env: Mapping[str, str], *, hooks: bool, beads: bool, taken: frozenset[str] = frozenset()) -> int:
    """0 when the plan was written (or nothing was missing), else the refusal's exit code (2)."""
    done = init.write_plan(root, env, taken, SettingsConfig(beads=beads, no_hooks=not hooks))
    return done if isinstance(done, int) else 0
