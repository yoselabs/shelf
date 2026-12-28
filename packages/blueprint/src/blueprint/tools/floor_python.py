from __future__ import annotations

import re
import tomllib
from typing import TYPE_CHECKING

from blueprint.model_walk import as_list, toml_table

if TYPE_CHECKING:
    from pathlib import Path

_LOWER = re.compile(r">=\s*(\d+)\.(\d+)")
_TARGET = re.compile(r"(?:py(\d)(\d+)|(\d+)\.(\d+)(?:\.\d+)?)$")
_KEYS = {"ruff": "target-version", "pyrefly": "python-version"}


def _target_manifest(manifest: Path) -> dict[str, object]:
    return tomllib.loads(manifest.read_text(encoding="utf-8")) if manifest.is_file() else {}


def _requires_python(manifest: Path) -> tuple[int, int] | None:
    spec = str(toml_table(_target_manifest(manifest), "project").get("requires-python", ""))
    match = _LOWER.search(spec)
    return (int(match[1]), int(match[2])) if match else None


def _minimum(repo: Path, file: str) -> tuple[int, int] | None:
    folder = (repo / file).parent
    while folder.is_relative_to(repo):
        data = _target_manifest(folder / "pyproject.toml")
        if low := _requires_python(folder / "pyproject.toml"):
            return low
        workspace = toml_table(data, "tool", "uv", "workspace")
        excluded = {p for pattern in as_list(workspace.get("exclude")) for p in sorted(folder.glob(str(pattern)))}
        members = {p for pattern in as_list(workspace.get("members")) for p in sorted(folder.glob(str(pattern)))} - excluded
        floors = [low for member in sorted(members) if (low := _requires_python(member / "pyproject.toml"))]
        if floors:
            return min(floors)
        folder = folder.parent
    return None


def weakness(repo: Path, file: str, tool: str, settings: dict[str, object]) -> tuple[str, str] | None:
    key = _KEYS.get(tool)
    if key is None or key not in settings:
        return None
    value = settings[key]
    target = _TARGET.fullmatch(str(value))
    minimum = _minimum(repo, file)
    if target is None or minimum is None:
        return None
    version = (int(target[1] or target[3]), int(target[2] or target[4]))
    if version < minimum:
        return f"{tool}.{key}", f"is {value!r}, below the project's requires-python >= {minimum[0]}.{minimum[1]}"
    return None
