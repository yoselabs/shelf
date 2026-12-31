from __future__ import annotations

from typing import TYPE_CHECKING

from blueprint import floor_pins, initial_setup
from blueprint.concerns.mise import tool_pins

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path


def lines(repo: Path, needed: dict[str, str], env: Mapping[str, str], *, fresh: bool) -> list[str]:
    defaults = initial_setup.pins()
    return [
        (initial_setup.pin(tool, version.removeprefix("v")) if fresh else None) or floor_pins.line(tool, version.removeprefix("v"))
        for tool in needed
        if (version := (tool_pins.installed_version(tool, env, repo) or (defaults.get(tool) if fresh else None)))
    ]
