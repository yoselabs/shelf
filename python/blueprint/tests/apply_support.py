from __future__ import annotations

from typing import TYPE_CHECKING

from blueprint.config import SettingsConfig

from blueprint import init

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path


def apply_plan(root: Path, env: Mapping[str, str], *, hooks: bool, beads: bool, taken: frozenset[str] = frozenset()) -> int:
    done = init.write_plan(root, env, taken, SettingsConfig(beads=beads, no_hooks=not hooks))
    return done if isinstance(done, int) else 0
