from __future__ import annotations

import re
from typing import TYPE_CHECKING

from blueprint.model import as_strs, toml_table
from blueprint.tools import uv

if TYPE_CHECKING:
    from blueprint.model import Context

_DEPENDENCY_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")


def has_dependency(ctx: Context, pyproject: str, package: str) -> bool:
    data = ctx.toml(pyproject)
    specs = as_strs(toml_table(data, "dependency-groups").get("dev"))
    names = [m.group(0).lower().replace("_", "-").replace(".", "-") for g in specs if (m := _DEPENDENCY_NAME.match(g))]
    source = toml_table(data, "tool", uv.TABLE, "sources").get(package)
    return package in names and isinstance(source, dict) and "git" in source
