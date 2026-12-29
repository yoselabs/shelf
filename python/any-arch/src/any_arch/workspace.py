from __future__ import annotations

import tomllib
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pathlib import Path


def members(root: Path) -> dict[str, Path]:
    manifest = root / "pyproject.toml"
    data = tomllib.loads(manifest.read_text(encoding="utf-8")) if manifest.is_file() else {}
    config = data.get("tool", {}).get("uv", {}).get("workspace", {})
    excluded = {p for pattern in config.get("exclude", []) for p in sorted(root.glob(pattern))}
    return {
        path.name: path
        for path in sorted({p for pattern in config.get("members", []) for p in sorted(root.glob(pattern))})
        if path not in excluded and (path / "pyproject.toml").is_file()
    }
