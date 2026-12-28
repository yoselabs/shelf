from __future__ import annotations

import re
import tomllib
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Callable


def _requires_dist(previous: dict[str, object], current: dict[str, object], floor: Callable[[str, str], bool]) -> None:
    a, b = previous.get("requires-dist", []), current.get("requires-dist", [])
    if not isinstance(a, list) or not isinstance(b, list) or len(a) != len(b):
        return
    previous_requirements: list[object] = a
    current_requirements: list[object] = b
    for dep_a, dep_b in zip(previous_requirements, current_requirements, strict=True):
        if not isinstance(dep_a, dict) or not isinstance(dep_b, dict):
            continue
        before: dict[str, object] = dep_a
        after: dict[str, object] = dep_b
        name = before.get("name")
        old, new = before.get("specifier"), after.get("specifier")
        if isinstance(name, str) and isinstance(old, str) and isinstance(new, str) and floor(name + old, name + new):
            after["specifier"] = old


def equivalent(old: str, new: str, versions: dict[str, tuple[str, str, str]], floor: Callable[[str, str], bool]) -> bool:
    before, after = tomllib.loads(old), tomllib.loads(new)
    a, b = before.get("package", []), after.get("package", [])
    if len(a) != len(b):
        return False
    for previous, current in zip(a, b, strict=True):
        name = previous.get("name")
        source = previous.get("source", {})
        workspace = source.get("editable") or source.get("virtual")
        if name in versions:
            path, old_version, new_version = versions[name]
            if workspace == path and previous.get("version") == old_version and current.get("version") == new_version:
                current["version"] = old_version
        if isinstance(workspace, str) and re.fullmatch(r"packages/[^/]+", workspace):
            _requires_dist(previous.get("metadata", {}), current.get("metadata", {}), floor)
    return before == after
