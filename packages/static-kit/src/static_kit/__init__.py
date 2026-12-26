from __future__ import annotations

from pathlib import Path

__all__ = ["kit_dir", "module_names"]


def kit_dir() -> Path:
    return Path(__file__).parent


def module_names() -> list[str]:
    return sorted(p.name for p in kit_dir().glob("*.js"))
