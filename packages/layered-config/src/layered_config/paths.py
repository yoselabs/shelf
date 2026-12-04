"""A path field: `~` expands against the home the load was given (never the environment) and the result must be absolute."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated, LiteralString

from pydantic import AfterValidator, BeforeValidator, ValidationInfo
from pydantic_core import PydanticCustomError

RelativePathError: LiteralString = "relative_path"
"""The pydantic error type a relative path raises; map it to your own reason in `ConfigLayers(by_error=...)`."""


def _expand(value: object, info: ValidationInfo) -> object:
    home = info.context.get("home") if isinstance(info.context, dict) else None
    if not isinstance(value, str) or not isinstance(home, Path):
        return value
    if value == "~":
        return home
    return home / value[2:] if value.startswith("~/") else value


def _absolute(path: Path) -> Path:
    if not path.is_absolute():
        raise PydanticCustomError(RelativePathError, "must be an absolute path: {path}", {"path": str(path)})
    return path


HomePath = Annotated[Path, BeforeValidator(_expand), AfterValidator(_absolute)]
"""`Path`, `~` and `~/x` expanded against the load's `home`, a relative path refused as `RelativePathError`."""
