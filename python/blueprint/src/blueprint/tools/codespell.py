from __future__ import annotations

import tomllib
from typing import TYPE_CHECKING

from blueprint.model_walk import toml_table
from blueprint.tools import uv as uv_tool

if TYPE_CHECKING:
    from pathlib import Path

RC = ".codespellrc"

NAME = "codespell"


def configured(root: Path) -> bool:
    manifest = root / uv_tool.PROJECT
    data = tomllib.loads(manifest.read_text(encoding="utf-8")) if manifest.is_file() else {}
    return (root / RC).is_file() or NAME in toml_table(data, "tool")
